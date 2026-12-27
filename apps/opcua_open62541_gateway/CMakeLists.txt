cmake_minimum_required(VERSION 3.24)

project(idp_opcua_open62541_gateway VERSION 0.1.0 LANGUAGES CXX)

option(IDP_ENABLE_HTTP_SOURCE "Enable the Central HTTP snapshot source" ON)

find_package(open62541 1.5.6 CONFIG REQUIRED)
find_package(nlohmann_json 3.11 CONFIG REQUIRED)
if(IDP_ENABLE_HTTP_SOURCE)
    find_package(CURL REQUIRED)
endif()

add_executable(idp-opcua-open62541 src/main.cpp)
target_compile_features(idp-opcua-open62541 PRIVATE cxx_std_20)
if(MSVC)
    target_compile_options(idp-opcua-open62541 PRIVATE /W4 /permissive-)
else()
    target_compile_options(
        idp-opcua-open62541
        PRIVATE
        -Wall
        -Wextra
        -Wpedantic
        -Wconversion
        -Wshadow
    )
endif()
target_compile_definitions(
    idp-opcua-open62541
    PRIVATE IDP_ENABLE_HTTP_SOURCE=$<BOOL:${IDP_ENABLE_HTTP_SOURCE}>
)
target_link_libraries(
    idp-opcua-open62541
    PRIVATE
        open62541::open62541
        nlohmann_json::nlohmann_json
)
if(IDP_ENABLE_HTTP_SOURCE)
    target_link_libraries(idp-opcua-open62541 PRIVATE CURL::libcurl)
endif()
if(WIN32)
    # OpenSSL's Windows certificate-store helpers use Crypt32 APIs when the
    # secure open62541 build is linked statically.
    target_link_libraries(idp-opcua-open62541 PRIVATE Crypt32 ws2_32)
endif()

install(TARGETS idp-opcua-open62541 RUNTIME DESTINATION bin)
