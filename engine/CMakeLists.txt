# Spice Rush C++ engine (team/PLAN.md §1b). X owns this file; MATEI owns policies/.
cmake_minimum_required(VERSION 3.24)
project(spice CXX)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)  # spice_core is linked into the .so on Linux
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()
set(CMAKE_CXX_FLAGS_RELEASE "-O3 -DNDEBUG")
# -static: without it MinGW executables fail with exit 127 (runtime DLLs not found)
if(MINGW)
  add_link_options(-static)
endif()

file(GLOB ENGINE_SRC CONFIGURE_DEPENDS src/*.cpp)
file(GLOB POLICY_SRC CONFIGURE_DEPENDS policies/*.cpp)
list(FILTER ENGINE_SRC EXCLUDE REGEX ".*/(main|capi)\.cpp$")

add_library(spice_core STATIC ${ENGINE_SRC} ${POLICY_SRC})
target_include_directories(spice_core PUBLIC include third_party policies)

# batch runner CLI (Monte Carlo / Las Vegas sweeps) and the ctypes DLL — once X adds them
if(EXISTS ${CMAKE_CURRENT_SOURCE_DIR}/src/main.cpp)
  add_executable(spicesim src/main.cpp)
  target_link_libraries(spicesim spice_core)
endif()
if(EXISTS ${CMAKE_CURRENT_SOURCE_DIR}/src/capi.cpp)
  add_library(spicesim_c SHARED src/capi.cpp)
  target_link_libraries(spicesim_c spice_core)
  set_target_properties(spicesim_c PROPERTIES OUTPUT_NAME spicesim PREFIX "")
endif()

# tests: every tests/*.cpp is one doctest binary; `ctest` runs them all
enable_testing()
file(GLOB TEST_SRC CONFIGURE_DEPENDS tests/*.cpp)
foreach(t ${TEST_SRC})
  get_filename_component(n ${t} NAME_WE)
  add_executable(${n} ${t})
  target_link_libraries(${n} spice_core)
  add_test(NAME ${n} COMMAND ${n})
endforeach()
