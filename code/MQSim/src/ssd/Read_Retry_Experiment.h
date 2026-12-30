#ifndef READ_RETRY_EXPERIMENT_H
#define READ_RETRY_EXPERIMENT_H

#include <cstdint>
#include <list>
#include "../sim/Sim_Defs.h"

namespace SSD_Components {
class NVM_Transaction_Flash;
namespace ReadRetry {
void configure();
bool enabled();
sim_time_type command_delay(const std::list<NVM_Transaction_Flash*>& transactions);
void log_completion(unsigned int flow, uint64_t request, bool read, sim_time_type arrival,
                    sim_time_type enqueue, sim_time_type completion, uint64_t bytes);
void finish();
}
}
#endif
