# Out-of-tree build harness for ReachVariantTool.
#
# RVT upstream builds with Visual Studio + Qt VS Tools (QtMsBuild). This harness lets
# the same sources build with CMake + Ninja using a plain Qt install. It does not keep
# its own file list: it reads ReachVariantTool.vcxproj and zlib.vcxproj, so the
# upstream project files stay the single source of truth.
#
#   cmake -G Ninja -S rvt-cmake -B build/rvt -DCMAKE_BUILD_TYPE=Release
#         -DCMAKE_PREFIX_PATH=<qt>/  -DRVT_SOURCE_ROOT=<repo>/native/src
cmake_minimum_required(VERSION 3.24)
project(ReachVariantTool LANGUAGES C CXX)

set(RVT_SOURCE_ROOT "${CMAKE_CURRENT_LIST_DIR}/../src/rvt/native/src" CACHE PATH "RVT native/src folder")
set(RVT_DIR  "${RVT_SOURCE_ROOT}/ReachVariantTool")
set(ZLIB_DIR "${RVT_SOURCE_ROOT}/zlib")

function(rvt_items_from_vcxproj out_var vcxproj item_kind base_dir)
   file(READ "${vcxproj}" _xml)
   string(REGEX MATCHALL "<${item_kind} Include=\"[^\"]+\"" _matches "${_xml}")
   set(_result "")
   foreach(_m IN LISTS _matches)
      string(REGEX REPLACE "^<${item_kind} Include=\"([^\"]+)\"$" "\\1" _path "${_m}")
      string(REPLACE "\\" "/" _path "${_path}")
      list(APPEND _result "${base_dir}/${_path}")
   endforeach()
   set(${out_var} "${_result}" PARENT_SCOPE)
endfunction()

# Re-run configure if either project file changes.
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS
   "${RVT_DIR}/ReachVariantTool.vcxproj" "${ZLIB_DIR}/zlib.vcxproj")

find_package(Qt6 REQUIRED COMPONENTS Core Gui Widgets Help)

# ---- zlib (static) ---------------------------------------------------------
rvt_items_from_vcxproj(ZLIB_SOURCES "${ZLIB_DIR}/zlib.vcxproj" ClCompile "${ZLIB_DIR}")
if(NOT ZLIB_SOURCES)
   file(GLOB ZLIB_SOURCES "${ZLIB_DIR}/*.c")
endif()
add_library(rvt_zlib STATIC ${ZLIB_SOURCES})
target_include_directories(rvt_zlib PUBLIC "${ZLIB_DIR}")
target_compile_definitions(rvt_zlib PRIVATE _CRT_SECURE_NO_DEPRECATE _CRT_NONSTDC_NO_DEPRECATE)

# ---- ReachVariantTool ------------------------------------------------------
set(VCX "${RVT_DIR}/ReachVariantTool.vcxproj")
rvt_items_from_vcxproj(RVT_CPP     "${VCX}" ClCompile        "${RVT_DIR}")
rvt_items_from_vcxproj(RVT_H       "${VCX}" ClInclude        "${RVT_DIR}")
rvt_items_from_vcxproj(RVT_MOC     "${VCX}" QtMoc            "${RVT_DIR}")
rvt_items_from_vcxproj(RVT_UI      "${VCX}" QtUic            "${RVT_DIR}")
rvt_items_from_vcxproj(RVT_QRC     "${VCX}" QtRcc            "${RVT_DIR}")
rvt_items_from_vcxproj(RVT_RC      "${VCX}" ResourceCompile  "${RVT_DIR}")
list(FILTER RVT_H   INCLUDE REGEX "\\.(h|hpp)$")
list(FILTER RVT_MOC INCLUDE REGEX "\\.(h|hpp)$")

set(CMAKE_AUTOMOC ON)
set(CMAKE_AUTOUIC ON)
set(CMAKE_AUTORCC ON)
set(CMAKE_AUTOUIC_SEARCH_PATHS "${RVT_DIR}/ui" "${RVT_DIR}/ui/main_window" "${RVT_DIR}/ui/script_editor" "${RVT_DIR}/ui/options_window")

add_executable(ReachVariantTool ${RVT_CPP} ${RVT_H} ${RVT_MOC} ${RVT_UI} ${RVT_QRC} ${RVT_RC})
target_include_directories(ReachVariantTool PRIVATE "${RVT_DIR}" "${ZLIB_DIR}")
target_compile_definitions(ReachVariantTool PRIVATE _CONSOLE)
target_compile_features(ReachVariantTool PRIVATE cxx_std_23)
if(MSVC)
   target_compile_options(ReachVariantTool PRIVATE /bigobj /wd26812 /Zc:__cplusplus /permissive-)
endif()
target_link_libraries(ReachVariantTool PRIVATE rvt_zlib Qt6::Core Qt6::Gui Qt6::Widgets Qt6::Help)
set_target_properties(ReachVariantTool PROPERTIES WIN32_EXECUTABLE OFF)
