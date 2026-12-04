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

# Default map: embed the server's YAMLs at configure time (re-run when they change)
set(SPICE_MAP_DIR ${CMAKE_CURRENT_SOURCE_DIR}/../game-server/src/main/resources/config)
foreach(f zones stores suppliers)
  set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${SPICE_MAP_DIR}/${f}.yaml)
  file(READ ${SPICE_MAP_DIR}/${f}.yaml _yaml)
  string(TOUPPER ${f} _F)
  set(SPICE_${_F}_YAML "${_yaml}")
endforeach()
configure_file(src/default_map_yaml.hpp.in ${CMAKE_CURRENT_BINARY_DIR}/generated/default_map_yaml.hpp @ONLY)

add_library(spice_core STATIC ${ENGINE_SRC} ${POLICY_SRC})
find_package(Threads REQUIRED)  # batch runner (X3): one std::thread per core
target_link_libraries(spice_core PUBLIC Threads::Threads)
target_include_directories(spice_core PUBLIC include third_party policies src
                           ${CMAKE_CURRENT_BINARY_DIR}/generated)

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

# C++ live bot (X2, engine/bot/**): spice_bot library + spicebot_cpp executable; the
# test_engine_bot_* tests also link spice_bot. cpp-httplib needs ws2_32 on Windows.
file(GLOB BOT_SRC CONFIGURE_DEPENDS bot/*.cpp)
list(FILTER BOT_SRC EXCLUDE REGEX ".*/main\\.cpp$")
if(BOT_SRC)
  find_package(Threads REQUIRED)
  add_library(spice_bot STATIC ${BOT_SRC})
  target_include_directories(spice_bot PUBLIC bot)
  target_link_libraries(spice_bot PUBLIC spice_core Threads::Threads)
  if(WIN32)
    target_link_libraries(spice_bot PUBLIC ws2_32 winmm)
    target_compile_definitions(spice_bot PUBLIC _WIN32_WINNT=0x0A00)  # cpp-httplib: Windows 10+
  endif()
  add_executable(spicebot_cpp bot/main.cpp)
  target_link_libraries(spicebot_cpp spice_bot)
  foreach(t ${TEST_SRC})
    get_filename_component(n ${t} NAME_WE)
    if(n MATCHES "^test_engine_bot_")
      target_link_libraries(${n} spice_bot)
    endif()
  endforeach()
endif()
