#include "Read_Retry_Experiment.h"
#include "NVM_Transaction_Flash.h"
#include "../exec/Flash_Parameter_Set.h"
#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <iomanip>
#include <map>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace SSD_Components {
namespace ReadRetry {
namespace {
struct Condition {
    uint64_t pe, retention_months;
    double physical;
    double controller;
    uint64_t reads, retry_events;
};
struct Counts {
    uint64_t reads = 0, prepared = 0, retry_events = 0;
    uint64_t false_positive = 0, false_negative = 0;
    uint64_t extra_page_ns = 0, extra_die_ns = 0, commands = 0, multiplane = 0;
    uint64_t page_keys = 0, retry_keys = 0;
    uint64_t fresh_excluded = 0, fresh_keys = 0;
};
std::vector<Condition> conditions;
bool resident = false;
size_t age_levels;
uint64_t pages_per_region;
std::map<std::pair<uint64_t, uint64_t>, uint64_t> first_writes;
Counts counts;
uint64_t seed, serial_ns, prep_ns, saving_ns;
double threshold;
std::ofstream summary, cell_output, host_io;

std::string setting(const char* name, const char* fallback = "") {
    const char* value = std::getenv(name);
    return value ? value : fallback;
}

uint64_t integer(const std::string& value) {
    if (value.empty() || value.find_first_not_of("0123456789") != std::string::npos)
        throw std::invalid_argument("Expected unsigned integer: " + value);
    return std::stoull(value);
}

double probability(const std::string& value) {
    size_t end;
    const double result = std::stod(value, &end);
    if (end != value.size() || !std::isfinite(result) || result < 0 || result > 1)
        throw std::invalid_argument("Invalid retry probability: " + value);
    return result;
}

std::vector<std::string> fields(std::string line) {
    if (!line.empty() && line.back() == '\r') line.pop_back();
    std::istringstream in(line);
    std::vector<std::string> result;
    for (std::string value; std::getline(in, value, ',');) result.push_back(value);
    return result;
}

void open_output(std::ofstream& out, const std::string& path) {
    out.exceptions(std::ios::badbit | std::ios::failbit);
    out.open(path);
}

// SplitMix64 finalizer. Separate salts keep the condition draw independent of
// the event draw. Neither uses physical dispatch order or the chosen action.
uint64_t mix(uint64_t x) {
    x += UINT64_C(0x9e3779b97f4a7c15);
    x = (x ^ (x >> 30)) * UINT64_C(0xbf58476d1ce4e5b9);
    x = (x ^ (x >> 27)) * UINT64_C(0x94d049bb133111eb);
    return x ^ (x >> 31);
}

void configure_resident() {
    pages_per_region = Flash_Parameter_Set::Page_No_Per_Block;
    if (pages_per_region == 0) throw std::invalid_argument("Expected a positive NAND pages-per-block setting");
    std::set<uint64_t> pe, ages;
    for (const auto& cell : conditions) {
        pe.insert(cell.pe);
        ages.insert(cell.retention_months);
    }
    age_levels = ages.size();
    if (pe.size() * age_levels != conditions.size())
        throw std::invalid_argument("The resident profile requires a rectangular PE by retention grid");
    std::sort(conditions.begin(), conditions.end(), [](const Condition& a, const Condition& b) {
        return a.pe != b.pe ? a.pe < b.pe : a.retention_months < b.retention_months;
    });
    std::ifstream file(setting("NAND_FIRST_WRITES"));
    std::string line;
    const std::vector<std::string> header{"flow", "lpa", "first_write_request"};
    if (!std::getline(file, line) || fields(line) != header)
        throw std::invalid_argument("NAND_FIRST_WRITES must contain flow,lpa,first_write_request");
    while (std::getline(file, line)) {
        const auto row = fields(line);
        if (row.size() != header.size()) throw std::invalid_argument("Invalid first-write row: " + line);
        const auto key = std::make_pair(integer(row[0]), integer(row[1]));
        const auto ordinal = integer(row[2]);
        if (ordinal == 0 || !first_writes.emplace(key, ordinal).second)
            throw std::invalid_argument("Duplicate page or zero request ordinal in first-write table: " + line);
    }
    if (file.bad()) throw std::runtime_error("Error while reading NAND_FIRST_WRITES");
}

size_t resident_cell(uint64_t flow_key, uint64_t lpa) {
    // PE is fixed per logical block-sized region and retention age per logical page.
    const size_t row = mix(flow_key ^ UINT64_C(0x16a0f42e8a37b3c9) ^ (lpa / pages_per_region))
                       % (conditions.size() / age_levels);
    const size_t col = mix(flow_key ^ UINT64_C(0x7c4195de2db86655) ^ lpa) % age_levels;
    return row * age_levels + col;
}
}

void configure() {
    const std::string table = setting("NAND_RETRY_TABLE");
    if (!table.empty()) {
        const std::string mode = setting("NAND_RETRY_MODE");
        if (mode != "full" && mode != "reduced")
            throw std::invalid_argument("Set NAND_RETRY_MODE to full or reduced");
        serial_ns = integer(setting("NAND_RETRY_SERIAL_NS", "90000"));
        prep_ns = integer(setting("NAND_RETRY_PREP_NS", "5000"));
        saving_ns = integer(setting("NAND_RETRY_SAVING_NS", "41000"));
        if (saving_ns == 0 || saving_ns > serial_ns || prep_ns > saving_ns)
            throw std::invalid_argument("Require 0 <= prep <= saving <= serial and saving > 0");
        seed = integer(setting("NAND_RETRY_SEED", "1"));
        const std::string override_threshold = setting("NAND_RETRY_THRESHOLD");
        threshold = override_threshold.empty() ? double(prep_ns) / saving_ns : probability(override_threshold);

        std::ifstream file(table);
        std::string line;
        if (!std::getline(file, line)) throw std::invalid_argument("Cannot read retry table: " + table);
        const auto header = fields(line);
        if (header.size() < 4 || header[0] != "pe" || header[1] != "retention_months" ||
                header[2] != "full" || header[3] != "reduced")
            throw std::invalid_argument("Expected retry table beginning pe,retention_months,full,reduced");
        std::set<std::pair<uint64_t, uint64_t>> seen;
        while (std::getline(file, line)) {
            const auto row = fields(line);
            if (row.size() != header.size())
                throw std::invalid_argument("Malformed retry table row: " + line);
            const auto pe = integer(row[0]), months = integer(row[1]);
            if (!seen.emplace(pe, months).second)
                throw std::invalid_argument("Duplicate retry table row: " + line);
            const double physical = probability(row[2]), reconstructed = probability(row[3]);
            conditions.push_back({pe, months, physical, mode == "full" ? physical : reconstructed, 0, 0});
        }
        if (conditions.empty()) throw std::invalid_argument("Empty retry table: " + table);
        const auto profile = setting("NAND_RETRY_PROFILE", "event");
        if (profile != "event" && profile != "resident") throw std::invalid_argument("Unknown NAND_RETRY_PROFILE: " + profile);
        resident = profile == "resident";
        if (resident) configure_resident();
        const std::string summary_path = setting("NAND_RETRY_SUMMARY", "retry_summary.csv");
        open_output(summary, summary_path);
        open_output(cell_output, summary_path + ".cells.csv");
    }
    const std::string host_path = setting("NAND_HOST_IO");
    if (!host_path.empty()) {
        open_output(host_io, host_path);
        host_io << "flow,request,read,arrival_ns,enqueue_ns,completion_ns,bytes\n";
    }
}

bool enabled() { return !conditions.empty(); }

sim_time_type command_delay(const std::list<NVM_Transaction_Flash*>& transactions) {
    if (!enabled()) return 0;
    sim_time_type longest = 0;
    bool has_host_read = false;
    for (const auto* transaction : transactions) {
        const User_Request* request = transaction->UserIORequest;
        if (transaction->Source != Transaction_Source_Type::USERIO || !request || request->Type != UserRequestType::READ)
            continue;
        const uint64_t flow_key = mix(seed ^ request->Stream_id);
        const uint64_t key = mix(mix(flow_key ^ request->Experiment_sequence) ^ transaction->LPA);
        if (resident) {
            const auto birth = first_writes.find({request->Stream_id, transaction->LPA});
            if (birth != first_writes.end() && birth->second < request->Experiment_sequence) {
                ++counts.fresh_excluded;
                counts.fresh_keys ^= key;
                continue;
            }
        }
        has_host_read = true;
        const size_t index = resident ? resident_cell(flow_key, transaction->LPA)
                                      : mix(key ^ UINT64_C(0x8f842417ac8289bc)) % conditions.size();
        auto& cell = conditions[index];
        const double variate = (mix(key ^ UINT64_C(0x8c71cc88ebfa7399)) >> 11) / 9007199254740992.0;
        const bool retry = variate < cell.physical;
        const bool prepare = cell.controller >= threshold;
        const bool full_action = cell.physical >= threshold;
        const sim_time_type delay = (prepare ? prep_ns : 0) + (retry ? serial_ns - (prepare ? saving_ns : 0) : 0);
        ++cell.reads;
        cell.retry_events += retry;
        ++counts.reads;
        counts.prepared += prepare;
        counts.retry_events += retry;
        counts.false_positive += prepare && !full_action;
        counts.false_negative += !prepare && full_action;
        counts.extra_page_ns += delay;
        counts.page_keys ^= key;
        if (retry) counts.retry_keys ^= key;
        longest = std::max(longest, delay);
    }
    if (has_host_read) {
        ++counts.commands;
        counts.multiplane += transactions.size() > 1;
        counts.extra_die_ns += longest; // planes in a multi-plane command sense concurrently
    }
    return longest;
}

void log_completion(unsigned int flow, uint64_t request, bool read, sim_time_type arrival,
                    sim_time_type enqueue, sim_time_type completion, uint64_t bytes) {
    if (host_io.is_open())
        host_io << flow << ',' << request << ',' << read << ',' << arrival << ',' << enqueue
                << ',' << completion << ',' << bytes << '\n';
}

void finish() {
    if (summary.is_open()) {
        summary << "reads,prepared,retry_events,false_positive,false_negative,extra_page_ns,extra_die_ns,commands,commands_multiplane,page_keys_xor,retry_keys_xor,fresh_excluded,fresh_keys_xor\n"
                << counts.reads << ',' << counts.prepared << ',' << counts.retry_events << ','
                << counts.false_positive << ',' << counts.false_negative << ',' << counts.extra_page_ns << ','
                << counts.extra_die_ns << ',' << counts.commands << ',' << counts.multiplane << ','
                << counts.page_keys << ',' << counts.retry_keys << ',' << counts.fresh_excluded << ',' << counts.fresh_keys << '\n';
        summary.close();
        cell_output << "pe,retention_months,full,controller,threshold,reads,retry_events,prepared,false_positive,false_negative\n"
                    << std::setprecision(17);
        for (const auto& cell : conditions) {
            const bool prepare = cell.controller >= threshold, full_action = cell.physical >= threshold;
            cell_output << cell.pe << ',' << cell.retention_months << ',' << cell.physical << ',' << cell.controller
                        << ',' << threshold << ',' << cell.reads << ',' << cell.retry_events << ','
                        << (prepare ? cell.reads : 0) << ',' << (prepare && !full_action ? cell.reads : 0) << ','
                        << (!prepare && full_action ? cell.reads : 0) << '\n';
        }
        cell_output.close();
    }
    if (host_io.is_open()) host_io.close();
}
}
}
