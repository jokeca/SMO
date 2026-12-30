# Keep the link order and optimization levels of the study executable.
CXX ?= g++
CXXFLAGS ?= -O2
MODULES := exec host nvm_chip nvm_chip/flash_memory sim ssd utils
SRC_DIRS := $(addprefix src/,$(MODULES))
SOURCES := src/main.cpp $(foreach dir,$(SRC_DIRS),$(sort $(wildcard $(dir)/*.cpp)))
OBJECTS := $(patsubst src/%.cpp,build/%.o,$(SOURCES))
INCLUDES := $(addprefix -I,$(SRC_DIRS) src)

.PHONY: all clean
all: MQSim

MQSim: $(OBJECTS)
	$(CXX) $(LDFLAGS) $^ $(LDLIBS) -o $@

build/exec/SSD_Device.o build/ssd/Address_Mapping_Unit_Page_Level.o build/ssd/FTL.o: CXXFLAGS = -O3

build/%.o: src/%.cpp Makefile
	@mkdir -p $(@D)
	$(CXX) $(CPPFLAGS) -std=c++11 $(CXXFLAGS) -MMD -MP $(INCLUDES) -c $< -o $@

clean:
	rm -rf build MQSim

-include $(OBJECTS:.o=.d)
