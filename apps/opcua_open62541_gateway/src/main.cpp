#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <winsock2.h>
#include <ws2tcpip.h>
#else
#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <unistd.h>
#endif

#include <open62541/plugin/accesscontrol_default.h>
#include <open62541/plugin/log_stdout.h>
#include <open62541/server.h>
#include <open62541/server_config_default.h>

#if IDP_ENABLE_HTTP_SOURCE
#include <curl/curl.h>
#endif
#include <nlohmann/json.hpp>

#include <atomic>
#include <array>
#include <cerrno>
#include <chrono>
#include <cctype>
#include <cstdint>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iostream>
#include <iterator>
#include <map>
#include <mutex>
#include <optional>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

namespace {

using Json = nlohmann::json;
using SteadyClock = std::chrono::steady_clock;

volatile std::sig_atomic_t running = 1;

struct Options {
    std::string apiUrl = "http://127.0.0.1:8081/api/v1/canonical";
    std::string snapshotFile;
    std::string certificate;
    std::string privateKey;
    std::string trustCertificate;
    std::string applicationUri = "urn:idp:community:opcua:server";
    std::string namespaceUri = "urn:idp:community:telemetry";
    std::string siteId = "example-site";
    std::string listenAddress = "127.0.0.1";
    unsigned int port = 4841;
    unsigned int pushPort = 0;
    std::size_t expectedPoints = 1;
};

struct SnapshotState {
    std::mutex mutex;
    std::string body;
    std::string error;
    std::uint64_t generation = 0;
    SteadyClock::time_point lastSuccess{};
    bool hasSuccess = false;
};

struct PointNodes {
    std::string valueType;
};

void stopHandler(int) {
    running = 0;
}

[[noreturn]] void usage(const char *program) {
    std::cerr
        << "Usage: " << program
        << " --certificate FILE --private-key FILE --trust-certificate FILE"
        << " [--port 4841] [--api-url URL | --snapshot-file FILE]"
        << " [--push-port 4842]"
        << " [--expected-points 1]\n";
    std::exit(EXIT_FAILURE);
}

unsigned int parseUnsigned(const std::string &value, const char *name) {
    std::size_t consumed = 0;
    const auto parsed = std::stoul(value, &consumed, 10);
    if(consumed != value.size())
        throw std::invalid_argument(std::string(name) + " must be an integer");
    return static_cast<unsigned int>(parsed);
}

Options parseOptions(int argc, char **argv) {
    Options options;
    for(int index = 1; index < argc; ++index) {
        const std::string argument = argv[index];
        if(index + 1 >= argc)
            usage(argv[0]);
        const std::string value = argv[++index];
        if(argument == "--api-url")
            options.apiUrl = value;
        else if(argument == "--snapshot-file")
            options.snapshotFile = value;
        else if(argument == "--certificate")
            options.certificate = value;
        else if(argument == "--private-key")
            options.privateKey = value;
        else if(argument == "--trust-certificate")
            options.trustCertificate = value;
        else if(argument == "--application-uri")
            options.applicationUri = value;
        else if(argument == "--namespace-uri")
            options.namespaceUri = value;
        else if(argument == "--site-id")
            options.siteId = value;
        else if(argument == "--listen-address")
            options.listenAddress = value;
        else if(argument == "--port")
            options.port = parseUnsigned(value, "port");
        else if(argument == "--push-port")
            options.pushPort = parseUnsigned(value, "push-port");
        else if(argument == "--expected-points")
            options.expectedPoints = parseUnsigned(value, "expected-points");
        else
            usage(argv[0]);
    }
    if(options.certificate.empty() || options.privateKey.empty() ||
       options.trustCertificate.empty() || options.port == 0 || options.port > 65535 ||
       options.pushPort > 65535)
        usage(argv[0]);
    return options;
}

UA_ByteString loadFile(const std::string &path) {
    std::ifstream input(path, std::ios::binary | std::ios::ate);
    if(!input)
        throw std::runtime_error("unable to open " + path);
    const auto size = input.tellg();
    if(size <= 0)
        throw std::runtime_error("empty file " + path);
    input.seekg(0, std::ios::beg);
    UA_ByteString result = UA_BYTESTRING_NULL;
    const auto status = UA_ByteString_allocBuffer(&result, static_cast<std::size_t>(size));
    if(status != UA_STATUSCODE_GOOD)
        throw std::bad_alloc();
    if(!input.read(reinterpret_cast<char *>(result.data), size)) {
        UA_ByteString_clear(&result);
        throw std::runtime_error("unable to read " + path);
    }
    return result;
}

#if IDP_ENABLE_HTTP_SOURCE
std::size_t appendCurlData(void *data, std::size_t size, std::size_t count, void *target) {
    const auto bytes = size * count;
    static_cast<std::string *>(target)->append(static_cast<const char *>(data), bytes);
    return bytes;
}
#endif

std::string fetchSnapshot(const std::string &url) {
#if IDP_ENABLE_HTTP_SOURCE
    CURL *curl = curl_easy_init();
    if(curl == nullptr)
        throw std::runtime_error("curl initialization failed");
    std::string body;
    curl_easy_setopt(curl, CURLOPT_URL, url.c_str());
    curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, appendCurlData);
    curl_easy_setopt(curl, CURLOPT_WRITEDATA, &body);
    curl_easy_setopt(curl, CURLOPT_CONNECTTIMEOUT_MS, 500L);
    curl_easy_setopt(curl, CURLOPT_TIMEOUT_MS, 2000L);
    curl_easy_setopt(curl, CURLOPT_NOSIGNAL, 1L);
    curl_easy_setopt(curl, CURLOPT_FAILONERROR, 1L);
    const auto result = curl_easy_perform(curl);
    long responseCode = 0;
    curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, &responseCode);
    curl_easy_cleanup(curl);
    if(result != CURLE_OK)
        throw std::runtime_error(curl_easy_strerror(result));
    if(responseCode != 200)
        throw std::runtime_error("Central API returned HTTP " + std::to_string(responseCode));
    return body;
#else
    (void)url;
    throw std::runtime_error("this build requires --snapshot-file");
#endif
}

std::string readSnapshotFile(const std::string &path) {
    std::ifstream input(path, std::ios::binary);
    if(!input)
        throw std::runtime_error("unable to open current-state snapshot " + path);
    std::string body(
        (std::istreambuf_iterator<char>(input)),
        std::istreambuf_iterator<char>());
    if(body.empty())
        throw std::runtime_error("current-state snapshot is empty");
    return body;
}

std::string loadSnapshot(const Options &options) {
    if(!options.snapshotFile.empty())
        return readSnapshotFile(options.snapshotFile);
    return fetchSnapshot(options.apiUrl);
}

UA_StatusCode readOnlyRights(
    UA_Server *, UA_AccessControl *, const UA_NodeId *, void *, const UA_NodeId *, void *) {
    return 0;
}

UA_Byte readOnlyAccess(
    UA_Server *, UA_AccessControl *, const UA_NodeId *, void *, const UA_NodeId *, void *) {
    return UA_ACCESSLEVELMASK_READ;
}

UA_Boolean denyExecutable(
    UA_Server *, UA_AccessControl *, const UA_NodeId *, void *, const UA_NodeId *, void *) {
    return false;
}

UA_Boolean denyExecutableOnObject(
    UA_Server *, UA_AccessControl *, const UA_NodeId *, void *, const UA_NodeId *, void *,
    const UA_NodeId *, void *) {
    return false;
}

UA_Boolean denyAddNode(
    UA_Server *, UA_AccessControl *, const UA_NodeId *, void *, const UA_AddNodesItem *) {
    return false;
}

UA_Boolean denyAddReference(
    UA_Server *, UA_AccessControl *, const UA_NodeId *, void *, const UA_AddReferencesItem *) {
    return false;
}

UA_Boolean denyDeleteNode(
    UA_Server *, UA_AccessControl *, const UA_NodeId *, void *, const UA_DeleteNodesItem *) {
    return false;
}

UA_Boolean denyDeleteReference(
    UA_Server *, UA_AccessControl *, const UA_NodeId *, void *, const UA_DeleteReferencesItem *) {
    return false;
}

UA_Boolean allowBrowse(
    UA_Server *, UA_AccessControl *, const UA_NodeId *, void *, const UA_NodeId *, void *) {
    return true;
}

#ifdef UA_ENABLE_HISTORIZING
UA_Boolean denyHistoryUpdate(
    UA_Server *, UA_AccessControl *, const UA_NodeId *, void *, const UA_NodeId *,
    UA_PerformUpdateType, const UA_DataValue *) {
    return false;
}

UA_Boolean denyHistoryDelete(
    UA_Server *, UA_AccessControl *, const UA_NodeId *, void *, const UA_NodeId *, UA_DateTime,
    UA_DateTime, bool) {
    return false;
}
#endif

void clearEndpoints(UA_ServerConfig *config) {
    UA_Array_delete(config->endpoints, config->endpointsSize,
                    &UA_TYPES[UA_TYPES_ENDPOINTDESCRIPTION]);
    config->endpoints = nullptr;
    config->endpointsSize = 0;
}

void keepOnlyBasic256Sha256SignAndEncrypt(UA_ServerConfig *config) {
    const UA_String requiredPolicy =
        UA_STRING_STATIC("http://opcfoundation.org/UA/SecurityPolicy#Basic256Sha256");
    std::size_t index = 0;
    while(index < config->endpointsSize) {
        UA_EndpointDescription *endpoint = &config->endpoints[index];
        const bool keep = endpoint->securityMode == UA_MESSAGESECURITYMODE_SIGNANDENCRYPT &&
                          UA_String_equal(&endpoint->securityPolicyUri, &requiredPolicy);
        if(keep) {
            ++index;
            continue;
        }
        UA_EndpointDescription_clear(endpoint);
        if(index + 1 < config->endpointsSize)
            config->endpoints[index] = config->endpoints[config->endpointsSize - 1];
        --config->endpointsSize;
    }
    if(config->endpointsSize == 0)
        throw std::runtime_error("no Basic256Sha256 SignAndEncrypt endpoint was created");
}

void configureReadOnlyCertificateAccess(
    UA_ServerConfig *config, const UA_ByteString *serverCertificate) {
    if(config->accessControl.clear != nullptr)
        config->accessControl.clear(&config->accessControl);
    const UA_String tokenPolicy =
        UA_STRING_STATIC("http://opcfoundation.org/UA/SecurityPolicy#Basic256Sha256");
    const auto result = UA_AccessControl_default(config, false, &tokenPolicy, 0, nullptr);
    if(result != UA_STATUSCODE_GOOD)
        throw std::runtime_error("unable to configure X.509 access control");
    // Keep the None security policy only for OPC UA discovery.  Some mature
    // clients open the initial discovery channel with None and then select
    // the secure certificate endpoint.  This does not create a None business
    // endpoint and does not permit anonymous sessions.
    const auto discoveryResult =
        UA_ServerConfig_addSecurityPolicyNone(config, serverCertificate);
    if(discoveryResult != UA_STATUSCODE_GOOD)
        throw std::runtime_error("unable to configure discovery security policy");
    config->securityPolicyNoneDiscoveryOnly = true;
    auto &access = config->accessControl;
    access.getUserRightsMask = readOnlyRights;
    access.getUserAccessLevel = readOnlyAccess;
    access.getUserExecutable = denyExecutable;
    access.getUserExecutableOnObject = denyExecutableOnObject;
    access.allowAddNode = denyAddNode;
    access.allowAddReference = denyAddReference;
    access.allowDeleteNode = denyDeleteNode;
    access.allowDeleteReference = denyDeleteReference;
    access.allowBrowseNode = allowBrowse;
#ifdef UA_ENABLE_HISTORIZING
    access.allowHistoryUpdateUpdateData = denyHistoryUpdate;
    access.allowHistoryUpdateDeleteRawModified = denyHistoryDelete;
#endif
    clearEndpoints(config);
    if(UA_ServerConfig_addAllEndpoints(config) != UA_STATUSCODE_GOOD)
        throw std::runtime_error("unable to rebuild secure endpoints");
    keepOnlyBasic256Sha256SignAndEncrypt(config);
}

std::string valueNodeId(const std::string &pointId) {
    return "IDP.Point." + pointId + ".Value";
}

std::string diagnosticNodeId(const std::string &pointId, const std::string &name) {
    return "IDP.Point." + pointId + ".Diagnostics." + name;
}

UA_StatusCode addObject(
    UA_Server *server, UA_UInt16 namespaceIndex, const std::string &nodeId,
    const std::string &browseName, const std::string &displayName, const UA_NodeId &parent,
    const UA_NodeId &typeDefinition) {
    UA_ObjectAttributes attributes = UA_ObjectAttributes_default;
    attributes.displayName =
        UA_LOCALIZEDTEXT_ALLOC("zh-CN", const_cast<char *>(displayName.c_str()));
    const auto result = UA_Server_addObjectNode(
        server, UA_NODEID_STRING(namespaceIndex, const_cast<char *>(nodeId.c_str())), parent,
        UA_NODEID_NUMERIC(0, UA_NS0ID_ORGANIZES),
        UA_QUALIFIEDNAME(namespaceIndex, const_cast<char *>(browseName.c_str())), typeDefinition,
        attributes, nullptr, nullptr);
    UA_ObjectAttributes_clear(&attributes);
    return result;
}

const UA_DataType *dataTypeFor(const std::string &valueType) {
    if(valueType == "BOOLEAN")
        return &UA_TYPES[UA_TYPES_BOOLEAN];
    if(valueType == "INT8")
        return &UA_TYPES[UA_TYPES_SBYTE];
    if(valueType == "UINT8")
        return &UA_TYPES[UA_TYPES_BYTE];
    if(valueType == "INT16")
        return &UA_TYPES[UA_TYPES_INT16];
    if(valueType == "UINT16")
        return &UA_TYPES[UA_TYPES_UINT16];
    if(valueType == "INT32")
        return &UA_TYPES[UA_TYPES_INT32];
    if(valueType == "UINT32")
        return &UA_TYPES[UA_TYPES_UINT32];
    if(valueType == "INT64")
        return &UA_TYPES[UA_TYPES_INT64];
    if(valueType == "UINT64")
        return &UA_TYPES[UA_TYPES_UINT64];
    if(valueType == "FLOAT32")
        return &UA_TYPES[UA_TYPES_FLOAT];
    if(valueType == "FLOAT64")
        return &UA_TYPES[UA_TYPES_DOUBLE];
    throw std::runtime_error("unsupported value_type " + valueType);
}

UA_StatusCode setVariantFromJson(
    UA_Variant *target, const Json &value, const std::string &valueType) {
    if(valueType == "BOOLEAN") {
        const UA_Boolean converted = value.is_boolean() && value.get<bool>();
        return UA_Variant_setScalarCopy(target, &converted, &UA_TYPES[UA_TYPES_BOOLEAN]);
    }
    if(valueType == "INT8") {
        const auto converted = static_cast<UA_SByte>(value.is_number() ? value.get<double>() : 0);
        return UA_Variant_setScalarCopy(target, &converted, &UA_TYPES[UA_TYPES_SBYTE]);
    }
    if(valueType == "UINT8") {
        const auto converted = static_cast<UA_Byte>(value.is_number() ? value.get<double>() : 0);
        return UA_Variant_setScalarCopy(target, &converted, &UA_TYPES[UA_TYPES_BYTE]);
    }
    if(valueType == "INT16") {
        const auto converted = static_cast<UA_Int16>(value.is_number() ? value.get<double>() : 0);
        return UA_Variant_setScalarCopy(target, &converted, &UA_TYPES[UA_TYPES_INT16]);
    }
    if(valueType == "UINT16") {
        const auto converted = static_cast<UA_UInt16>(value.is_number() ? value.get<double>() : 0);
        return UA_Variant_setScalarCopy(target, &converted, &UA_TYPES[UA_TYPES_UINT16]);
    }
    if(valueType == "INT32") {
        const auto converted = static_cast<UA_Int32>(value.is_number() ? value.get<double>() : 0);
        return UA_Variant_setScalarCopy(target, &converted, &UA_TYPES[UA_TYPES_INT32]);
    }
    if(valueType == "UINT32") {
        const auto converted = static_cast<UA_UInt32>(value.is_number() ? value.get<double>() : 0);
        return UA_Variant_setScalarCopy(target, &converted, &UA_TYPES[UA_TYPES_UINT32]);
    }
    if(valueType == "INT64") {
        const auto converted = static_cast<UA_Int64>(value.is_number() ? value.get<double>() : 0);
        return UA_Variant_setScalarCopy(target, &converted, &UA_TYPES[UA_TYPES_INT64]);
    }
    if(valueType == "UINT64") {
        const auto converted = static_cast<UA_UInt64>(value.is_number() ? value.get<double>() : 0);
        return UA_Variant_setScalarCopy(target, &converted, &UA_TYPES[UA_TYPES_UINT64]);
    }
    if(valueType == "FLOAT32") {
        const auto converted = static_cast<UA_Float>(value.is_number() ? value.get<double>() : 0);
        return UA_Variant_setScalarCopy(target, &converted, &UA_TYPES[UA_TYPES_FLOAT]);
    }
    if(valueType == "FLOAT64") {
        const auto converted = static_cast<UA_Double>(value.is_number() ? value.get<double>() : 0);
        return UA_Variant_setScalarCopy(target, &converted, &UA_TYPES[UA_TYPES_DOUBLE]);
    }
    return UA_STATUSCODE_BADTYPEMISMATCH;
}

UA_StatusCode addVariable(
    UA_Server *server, UA_UInt16 namespaceIndex, const std::string &nodeId,
    const std::string &browseName, const std::string &displayName, const UA_NodeId &parent,
    const Json &value, const std::string &valueType) {
    UA_VariableAttributes attributes = UA_VariableAttributes_default;
    attributes.displayName =
        UA_LOCALIZEDTEXT_ALLOC("zh-CN", const_cast<char *>(displayName.c_str()));
    attributes.accessLevel = UA_ACCESSLEVELMASK_READ;
    attributes.userAccessLevel = UA_ACCESSLEVELMASK_READ;
    attributes.minimumSamplingInterval = 100.0;
    attributes.dataType = dataTypeFor(valueType)->typeId;
    const auto variantResult = setVariantFromJson(&attributes.value, value, valueType);
    if(variantResult != UA_STATUSCODE_GOOD) {
        UA_VariableAttributes_clear(&attributes);
        return variantResult;
    }
    const auto result = UA_Server_addVariableNode(
        server, UA_NODEID_STRING(namespaceIndex, const_cast<char *>(nodeId.c_str())), parent,
        UA_NODEID_NUMERIC(0, UA_NS0ID_HASCOMPONENT),
        UA_QUALIFIEDNAME(namespaceIndex, const_cast<char *>(browseName.c_str())),
        UA_NODEID_NUMERIC(0, UA_NS0ID_BASEDATAVARIABLETYPE), attributes, nullptr, nullptr);
    UA_VariableAttributes_clear(&attributes);
    return result;
}

UA_StatusCode addReadOnlyInt64Variable(
    UA_Server *server, UA_UInt16 namespaceIndex, const std::string &nodeId,
    const std::string &browseName, const std::string &displayName, const UA_NodeId &parent,
    UA_Int64 initialValue) {
    UA_VariableAttributes attributes = UA_VariableAttributes_default;
    attributes.displayName =
        UA_LOCALIZEDTEXT_ALLOC("en-US", const_cast<char *>(displayName.c_str()));
    attributes.accessLevel = UA_ACCESSLEVELMASK_READ;
    attributes.userAccessLevel = UA_ACCESSLEVELMASK_READ;
    attributes.minimumSamplingInterval = 100.0;
    attributes.dataType = UA_TYPES[UA_TYPES_INT64].typeId;
    const auto variantResult =
        UA_Variant_setScalarCopy(&attributes.value, &initialValue, &UA_TYPES[UA_TYPES_INT64]);
    if(variantResult != UA_STATUSCODE_GOOD) {
        UA_VariableAttributes_clear(&attributes);
        return variantResult;
    }
    const auto result = UA_Server_addVariableNode(
        server, UA_NODEID_STRING(namespaceIndex, const_cast<char *>(nodeId.c_str())), parent,
        UA_NODEID_NUMERIC(0, UA_NS0ID_HASCOMPONENT),
        UA_QUALIFIEDNAME(namespaceIndex, const_cast<char *>(browseName.c_str())),
        UA_NODEID_NUMERIC(0, UA_NS0ID_BASEDATAVARIABLETYPE), attributes, nullptr, nullptr);
    UA_VariableAttributes_clear(&attributes);
    return result;
}

UA_StatusCode addDiagnosticVariable(
    UA_Server *server, UA_UInt16 namespaceIndex, const std::string &pointId,
    const std::string &name, const Json &value) {
    std::string type = "STRING";
    if(value.is_boolean())
        type = "BOOLEAN";
    else if(value.is_number_integer() || value.is_number_unsigned())
        type = "INT64";

    UA_VariableAttributes attributes = UA_VariableAttributes_default;
    attributes.displayName = UA_LOCALIZEDTEXT_ALLOC("en-US", const_cast<char *>(name.c_str()));
    attributes.accessLevel = UA_ACCESSLEVELMASK_READ;
    attributes.userAccessLevel = UA_ACCESSLEVELMASK_READ;
    if(type == "BOOLEAN") {
        const UA_Boolean converted = value.get<bool>();
        UA_Variant_setScalarCopy(&attributes.value, &converted, &UA_TYPES[UA_TYPES_BOOLEAN]);
        attributes.dataType = UA_TYPES[UA_TYPES_BOOLEAN].typeId;
    } else if(type == "INT64") {
        const auto converted = static_cast<UA_Int64>(value.get<std::int64_t>());
        UA_Variant_setScalarCopy(&attributes.value, &converted, &UA_TYPES[UA_TYPES_INT64]);
        attributes.dataType = UA_TYPES[UA_TYPES_INT64].typeId;
    } else {
        const std::string text = value.is_null() ? "" : value.get<std::string>();
        const UA_String converted =
            UA_STRING(const_cast<char *>(text.c_str()));
        UA_Variant_setScalarCopy(&attributes.value, &converted, &UA_TYPES[UA_TYPES_STRING]);
        attributes.dataType = UA_TYPES[UA_TYPES_STRING].typeId;
    }
    const auto diagnosticsId = "IDP.Point." + pointId + ".Diagnostics";
    const auto nodeId = diagnosticNodeId(pointId, name);
    const auto result = UA_Server_addVariableNode(
        server, UA_NODEID_STRING(namespaceIndex, const_cast<char *>(nodeId.c_str())),
        UA_NODEID_STRING(namespaceIndex, const_cast<char *>(diagnosticsId.c_str())),
        UA_NODEID_NUMERIC(0, UA_NS0ID_HASCOMPONENT),
        UA_QUALIFIEDNAME(namespaceIndex, const_cast<char *>(name.c_str())),
        UA_NODEID_NUMERIC(0, UA_NS0ID_BASEDATAVARIABLETYPE), attributes, nullptr, nullptr);
    UA_VariableAttributes_clear(&attributes);
    return result;
}

UA_StatusCode qualityStatus(const std::string &quality) {
    if(quality == "GOOD")
        return UA_STATUSCODE_GOOD;
    if(quality == "STALE")
        return UA_STATUSCODE_UNCERTAINDATASUBNORMAL;
    if(quality == "BAD_OUT_OF_RANGE")
        return UA_STATUSCODE_BADOUTOFRANGE;
    return UA_STATUSCODE_BAD;
}

std::optional<UA_DateTime> parseRfc3339(const std::string &value) {
    if(value.size() < 20 || value.back() != 'Z')
        return std::nullopt;
    int year = 0;
    int month = 0;
    int day = 0;
    int hour = 0;
    int minute = 0;
    int second = 0;
    if(std::sscanf(value.c_str(), "%d-%d-%dT%d:%d:%d", &year, &month, &day, &hour,
                   &minute, &second) != 6)
        return std::nullopt;
    const auto dayPoint = std::chrono::sys_days(
        std::chrono::year(year) / std::chrono::month(static_cast<unsigned int>(month)) /
        std::chrono::day(static_cast<unsigned int>(day)));
    if(!std::chrono::year_month_day(dayPoint).ok())
        return std::nullopt;
    const auto unixSeconds = std::chrono::duration_cast<std::chrono::seconds>(
                                 (dayPoint + std::chrono::hours(hour) +
                                  std::chrono::minutes(minute) + std::chrono::seconds(second))
                                     .time_since_epoch())
                                 .count();
    long milliseconds = 0;
    const auto decimal = value.find('.');
    if(decimal != std::string::npos) {
        std::string digits;
        for(std::size_t index = decimal + 1;
            index < value.size() && std::isdigit(static_cast<unsigned char>(value[index])); ++index)
            digits.push_back(value[index]);
        while(digits.size() < 3)
            digits.push_back('0');
        if(digits.size() > 3)
            digits.resize(3);
        milliseconds = digits.empty() ? 0 : std::stol(digits);
    }
    return UA_DateTime_fromUnixTime(static_cast<UA_Int64>(unixSeconds)) +
           milliseconds * UA_DATETIME_MSEC;
}

void requireGood(UA_StatusCode status, const std::string &operation) {
    if(status != UA_STATUSCODE_GOOD)
        throw std::runtime_error(operation + ": " + UA_StatusCode_name(status));
}

class AddressSpace {
public:
    AddressSpace(UA_Server *server, const Options &options)
        : server_(server), options_(options), namespaceIndex_(UA_Server_addNamespace(
                                                  server, options.namespaceUri.c_str())) {
        requireGood(
            addObject(server_, namespaceIndex_, "IDP", "IDP", "IDP",
                      UA_NODEID_NUMERIC(0, UA_NS0ID_OBJECTSFOLDER),
                      UA_NODEID_NUMERIC(0, UA_NS0ID_FOLDERTYPE)),
            "add IDP folder");
        requireGood(
            addObject(server_, namespaceIndex_, "IDP.Sites", "Sites", "Sites",
                      node("IDP"), UA_NODEID_NUMERIC(0, UA_NS0ID_FOLDERTYPE)),
            "add Sites folder");
        diagnosticsNodeId_ = "IDP.Diagnostics";
        requireGood(
            addObject(server_, namespaceIndex_, diagnosticsNodeId_, "Diagnostics", "Diagnostics",
                      node("IDP"), UA_NODEID_NUMERIC(0, UA_NS0ID_FOLDERTYPE)),
            "add server diagnostics folder");
        requireGood(
            addReadOnlyInt64Variable(
                server_, namespaceIndex_, diagnosticsNodeId_ + ".ServerHeartbeat",
                "ServerHeartbeat", "ServerHeartbeat", node(diagnosticsNodeId_), 0),
            "add server heartbeat");
        const auto siteNodeId = "IDP.Sites." + options_.siteId;
        requireGood(
            addObject(server_, namespaceIndex_, siteNodeId, options_.siteId, options_.siteId,
                      node("IDP.Sites"), UA_NODEID_NUMERIC(0, UA_NS0ID_FOLDERTYPE)),
            "add site folder");
        devicesNodeId_ = siteNodeId + ".Devices";
        requireGood(
            addObject(server_, namespaceIndex_, devicesNodeId_, "Devices", "Devices",
                      node(siteNodeId), UA_NODEID_NUMERIC(0, UA_NS0ID_FOLDERTYPE)),
            "add Devices folder");
    }

    std::size_t sync(const std::string &body) {
        const Json rows = Json::parse(body);
        if(!rows.is_array())
            throw std::runtime_error("canonical snapshot is not an array");
        for(const auto &row : rows) {
            const auto deviceId = row.at("device_id").get<std::string>();
            const auto pointId = row.at("point_id").get<std::string>();
            const auto valueType = row.at("value_type").get<std::string>();
            ensurePoint(deviceId, pointId, valueType, row);
            writePoint(pointId, valueType, row);
        }
        return rows.size();
    }

    void markBackendUnavailable() {
        for(const auto &[pointId, point] : points_) {
            const auto id = valueNodeId(pointId);
            UA_Variant existing;
            UA_Variant_init(&existing);
            if(UA_Server_readValue(server_, node(id), &existing) != UA_STATUSCODE_GOOD)
                continue;
            UA_DataValue dataValue;
            UA_DataValue_init(&dataValue);
            UA_Variant_copy(&existing, &dataValue.value);
            dataValue.hasValue = true;
            dataValue.hasStatus = true;
            dataValue.status = UA_STATUSCODE_BADNOCOMMUNICATION;
            dataValue.hasServerTimestamp = true;
            dataValue.serverTimestamp = UA_DateTime_now();
            UA_Server_writeDataValue(server_, node(id), dataValue);
            UA_DataValue_clear(&dataValue);
            UA_Variant_clear(&existing);
            (void)point;
        }
    }

    void writeServerHeartbeat(UA_Int64 heartbeat) {
        UA_Variant encoded;
        UA_Variant_init(&encoded);
        requireGood(UA_Variant_setScalarCopy(
                        &encoded, &heartbeat, &UA_TYPES[UA_TYPES_INT64]),
                    "encode server heartbeat");
        requireGood(
            UA_Server_writeValue(
                server_, node(diagnosticsNodeId_ + ".ServerHeartbeat"), encoded),
            "write server heartbeat");
        UA_Variant_clear(&encoded);
    }

private:
    UA_NodeId node(const std::string &value) const {
        return UA_NODEID_STRING(namespaceIndex_, const_cast<char *>(value.c_str()));
    }

    void ensurePoint(
        const std::string &deviceId, const std::string &pointId, const std::string &valueType,
        const Json &row) {
        if(points_.contains(pointId)) {
            if(points_.at(pointId).valueType != valueType)
                throw std::runtime_error("value_type changed for stable point " + pointId);
            return;
        }
        if(!devices_.contains(deviceId)) {
            requireGood(
                addObject(server_, namespaceIndex_, "IDP.Device." + deviceId, deviceId, deviceId,
                          node(devicesNodeId_), UA_NODEID_NUMERIC(0, UA_NS0ID_FOLDERTYPE)),
                "add device " + deviceId);
            devices_.insert(deviceId);
        }
        const auto pointNodeId = "IDP.Point." + pointId;
        requireGood(
            addObject(server_, namespaceIndex_, pointNodeId, pointId, pointId,
                      node("IDP.Device." + deviceId),
                      UA_NODEID_NUMERIC(0, UA_NS0ID_BASEOBJECTTYPE)),
            "add point " + pointId);
        requireGood(
            addVariable(server_, namespaceIndex_, valueNodeId(pointId), "Value", "Value",
                        node(pointNodeId), row.at("value"), valueType),
            "add point value " + pointId);
        const auto diagnosticsId = pointNodeId + ".Diagnostics";
        requireGood(
            addObject(server_, namespaceIndex_, diagnosticsId, "Diagnostics", "Diagnostics",
                      node(pointNodeId), UA_NODEID_NUMERIC(0, UA_NS0ID_FOLDERTYPE)),
            "add diagnostics " + pointId);
        const std::map<std::string, Json> diagnostics = diagnosticsFor(row);
        for(const auto &[name, value] : diagnostics)
            requireGood(addDiagnosticVariable(server_, namespaceIndex_, pointId, name, value),
                        "add diagnostic " + name);
        points_.emplace(pointId, PointNodes{valueType});
    }

    static std::map<std::string, Json> diagnosticsFor(const Json &row) {
        return {
            {"Quality", row.at("quality")},
            {"LeaderEdge", row.at("leader_edge_node_id")},
            {"FencingToken", row.at("fencing_token")},
            {"Sequence", row.at("sequence")},
            {"Discrepancy", row.at("discrepancy")},
            {"SourceCount", row.at("source_count")},
            {"EdgeTimeUtc", row.at("edge_time")},
            {"ReceivedAtUtc", row.at("received_at")},
        };
    }

    void writePoint(
        const std::string &pointId, const std::string &valueType, const Json &row) {
        UA_DataValue value;
        UA_DataValue_init(&value);
        requireGood(setVariantFromJson(&value.value, row.at("value"), valueType),
                    "encode value " + pointId);
        value.hasValue = true;
        value.hasStatus = true;
        value.status = qualityStatus(row.at("quality").get<std::string>());
        if(const auto source = parseRfc3339(row.at("edge_time").get<std::string>());
           source.has_value()) {
            value.hasSourceTimestamp = true;
            value.sourceTimestamp = *source;
        }
        value.hasServerTimestamp = true;
        value.serverTimestamp = UA_DateTime_now();
        requireGood(UA_Server_writeDataValue(server_, node(valueNodeId(pointId)), value),
                    "write value " + pointId);
        UA_DataValue_clear(&value);

        for(const auto &[name, diagnostic] : diagnosticsFor(row)) {
            UA_Variant encoded;
            UA_Variant_init(&encoded);
            if(diagnostic.is_boolean()) {
                const UA_Boolean converted = diagnostic.get<bool>();
                UA_Variant_setScalarCopy(&encoded, &converted, &UA_TYPES[UA_TYPES_BOOLEAN]);
            } else if(diagnostic.is_number_integer() || diagnostic.is_number_unsigned()) {
                const auto converted = static_cast<UA_Int64>(diagnostic.get<std::int64_t>());
                UA_Variant_setScalarCopy(&encoded, &converted, &UA_TYPES[UA_TYPES_INT64]);
            } else {
                const std::string text = diagnostic.is_null() ? "" : diagnostic.get<std::string>();
                const UA_String converted = UA_STRING(const_cast<char *>(text.c_str()));
                UA_Variant_setScalarCopy(&encoded, &converted, &UA_TYPES[UA_TYPES_STRING]);
            }
            requireGood(
                UA_Server_writeValue(server_, node(diagnosticNodeId(pointId, name)), encoded),
                "write diagnostic " + pointId + "." + name);
            UA_Variant_clear(&encoded);
        }
    }

    UA_Server *server_;
    const Options &options_;
    UA_UInt16 namespaceIndex_;
    std::string devicesNodeId_;
    std::string diagnosticsNodeId_;
    std::set<std::string> devices_;
    std::map<std::string, PointNodes> points_;
};

void snapshotWorker(const Options &options, SnapshotState &state, std::atomic<bool> &stop) {
    while(!stop.load()) {
        try {
            auto body = loadSnapshot(options);
            Json parsed = Json::parse(body);
            if(!parsed.is_array() || parsed.size() < options.expectedPoints)
                throw std::runtime_error("canonical snapshot point count is below the safety gate");
            {
                std::lock_guard lock(state.mutex);
                if(options.snapshotFile.empty() || body != state.body) {
                    state.body = std::move(body);
                    state.error.clear();
                    ++state.generation;
                    state.lastSuccess = SteadyClock::now();
                    state.hasSuccess = true;
                }
            }
        } catch(const std::exception &error) {
            std::lock_guard lock(state.mutex);
            state.error = error.what();
        }
        for(int tenth = 0; tenth < 10 && !stop.load(); ++tenth)
            std::this_thread::sleep_for(std::chrono::milliseconds(100));
    }
}

#ifdef _WIN32
using SocketHandle = SOCKET;
constexpr SocketHandle InvalidSocket = INVALID_SOCKET;
#else
using SocketHandle = int;
constexpr SocketHandle InvalidSocket = -1;
#endif

void closeSocket(SocketHandle socket) {
    if(socket == InvalidSocket)
        return;
#ifdef _WIN32
    closesocket(socket);
#else
    close(socket);
#endif
}

int socketError() {
#ifdef _WIN32
    return WSAGetLastError();
#else
    return errno;
#endif
}

bool isInterruptedOrWouldBlock(int error) {
#ifdef _WIN32
    return error == WSAEINTR || error == WSAEWOULDBLOCK;
#else
    return error == EINTR || error == EAGAIN || error == EWOULDBLOCK;
#endif
}

class InteractionPushReceiver {
public:
    explicit InteractionPushReceiver(unsigned int port) : port_(port) {
#ifdef _WIN32
        WSADATA data;
        const auto startupResult = WSAStartup(MAKEWORD(2, 2), &data);
        if(startupResult != 0)
            throw std::runtime_error("WSAStartup failed: " + std::to_string(startupResult));
#endif
        try {
            listener_ = createListener();
            worker_ = std::thread(&InteractionPushReceiver::run, this);
        } catch(...) {
#ifdef _WIN32
            WSACleanup();
#endif
            throw;
        }
    }

    ~InteractionPushReceiver() {
        stop_.store(true);
        if(worker_.joinable())
            worker_.join();
        closeSocket(listener_);
#ifdef _WIN32
        WSACleanup();
#endif
    }

    InteractionPushReceiver(const InteractionPushReceiver &) = delete;
    InteractionPushReceiver &operator=(const InteractionPushReceiver &) = delete;

    bool pop(Json &payload) {
        std::lock_guard lock(queueMutex_);
        if(!latest_.has_value())
            return false;
        payload = std::move(*latest_);
        latest_.reset();
        return true;
    }

    std::uint64_t accepted() const { return accepted_.load(); }
    std::uint64_t rejected() const { return rejected_.load(); }
    std::uint64_t replaced() const { return replaced_.load(); }

private:
    struct Client {
        SocketHandle socket = InvalidSocket;
        std::string buffer;
    };

    static constexpr std::size_t MaxClients = 16;

    SocketHandle createListener() const {
        const auto listener = ::socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
        if(listener == InvalidSocket)
            throw std::runtime_error("unable to create interaction push socket: " +
                                     std::to_string(socketError()));
        int reuse = 1;
        if(setsockopt(listener, SOL_SOCKET, SO_REUSEADDR,
#ifdef _WIN32
                      reinterpret_cast<const char *>(&reuse), sizeof(reuse)
#else
                      &reuse, sizeof(reuse)
#endif
                      ) != 0) {
            const auto error = socketError();
            closeSocket(listener);
            throw std::runtime_error("unable to configure interaction push socket: " +
                                     std::to_string(error));
        }
        sockaddr_in address{};
        address.sin_family = AF_INET;
        address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        address.sin_port = htons(static_cast<unsigned short>(port_));
        if(bind(listener, reinterpret_cast<const sockaddr *>(&address), sizeof(address)) != 0 ||
           listen(listener, static_cast<int>(MaxClients)) != 0) {
            const auto error = socketError();
            closeSocket(listener);
            throw std::runtime_error("unable to bind interaction push port " +
                                     std::to_string(port_) + ": " + std::to_string(error));
        }
        return listener;
    }

    void run() {
        std::vector<Client> clients;
        clients.reserve(MaxClients);
        while(!stop_.load()) {
            fd_set readSet;
            FD_ZERO(&readSet);
            FD_SET(listener_, &readSet);
            for(const auto &client : clients)
                FD_SET(client.socket, &readSet);
            timeval timeout{0, 200000};
#ifdef _WIN32
            const auto ready = select(0, &readSet, nullptr, nullptr, &timeout);
#else
            const auto ready = select(listener_ + 1, &readSet, nullptr, nullptr, &timeout);
#endif
            if(ready == 0)
                continue;
            if(ready < 0) {
                if(!isInterruptedOrWouldBlock(socketError()))
                    std::cerr << "interaction push listener select failed: " << socketError() << '\n';
                continue;
            }
            if(FD_ISSET(listener_, &readSet)) {
                sockaddr_storage peer{};
#ifdef _WIN32
                int peerLength = sizeof(peer);
#else
                socklen_t peerLength = sizeof(peer);
#endif
                const auto client = accept(listener_, reinterpret_cast<sockaddr *>(&peer), &peerLength);
                if(client == InvalidSocket) {
                    if(!stop_.load())
                        std::cerr << "interaction push accept failed: " << socketError() << '\n';
                } else if(clients.size() >= MaxClients) {
                    rejected_.fetch_add(1);
                    closeSocket(client);
                    std::cerr << "interaction push client rejected: connection limit reached\n";
                } else {
                    clients.push_back(Client{client, {}});
                }
            }

            for(std::size_t index = 0; index < clients.size();) {
                auto &client = clients[index];
                if(!FD_ISSET(client.socket, &readSet)) {
                    ++index;
                    continue;
                }
                if(handleClientReadable(client)) {
                    ++index;
                    continue;
                }
                closeSocket(client.socket);
                clients.erase(clients.begin() + static_cast<std::ptrdiff_t>(index));
            }
        }
        for(auto &client : clients)
            closeSocket(client.socket);
    }

    bool handleClientReadable(Client &client) {
        std::array<char, 8192> bytes{};
        const auto received = recv(client.socket, bytes.data(), static_cast<int>(bytes.size()), 0);
        if(received == 0)
            return false;
        if(received < 0) {
            if(isInterruptedOrWouldBlock(socketError()))
                return true;
            return false;
        }
        client.buffer.append(bytes.data(), static_cast<std::size_t>(received));
        std::size_t newline = 0;
        while((newline = client.buffer.find('\n')) != std::string::npos) {
            auto line = client.buffer.substr(0, newline);
            client.buffer.erase(0, newline + 1);
            if(line.empty())
                continue;
            try {
                const auto payload = Json::parse(line);
                if(!payload.is_array() || payload.empty())
                    throw std::runtime_error("payload must be a non-empty JSON array");
                {
                    std::lock_guard lock(queueMutex_);
                    if(latest_.has_value())
                        replaced_.fetch_add(1);
                    latest_ = payload;
                }
                accepted_.fetch_add(1);
            } catch(const std::exception &error) {
                rejected_.fetch_add(1);
                std::cerr << "interaction push payload rejected: " << error.what() << '\n';
            }
        }
        return true;
    }

    unsigned int port_;
    SocketHandle listener_ = InvalidSocket;
    std::atomic<bool> stop_ = false;
    std::thread worker_;
    std::mutex queueMutex_;
    std::optional<Json> latest_;
    std::atomic<std::uint64_t> accepted_ = 0;
    std::atomic<std::uint64_t> rejected_ = 0;
    std::atomic<std::uint64_t> replaced_ = 0;
};

void setApplicationIdentity(UA_ServerConfig *config, const Options &options) {
    UA_String_clear(&config->applicationDescription.applicationUri);
    config->applicationDescription.applicationUri =
        UA_STRING_ALLOC(options.applicationUri.c_str());
    UA_LocalizedText_clear(&config->applicationDescription.applicationName);
    config->applicationDescription.applicationName =
        UA_LOCALIZEDTEXT_ALLOC("zh-CN", "IDP Community OPC UA Gateway");
    UA_String_clear(&config->applicationDescription.productUri);
    config->applicationDescription.productUri =
        UA_STRING_ALLOC("urn:idp:community:opcua:product");
    for(std::size_t index = 0; index < config->endpointsSize; ++index) {
        auto &server = config->endpoints[index].server;
        UA_String_clear(&server.applicationUri);
        UA_String_copy(&config->applicationDescription.applicationUri, &server.applicationUri);
        UA_String_clear(&server.productUri);
        UA_String_copy(&config->applicationDescription.productUri, &server.productUri);
        UA_LocalizedText_clear(&server.applicationName);
        UA_LocalizedText_copy(
            &config->applicationDescription.applicationName, &server.applicationName);
    }
}

void setServerUrl(UA_ServerConfig *config, const Options &options) {
    UA_Array_delete(config->serverUrls, config->serverUrlsSize, &UA_TYPES[UA_TYPES_STRING]);
    config->serverUrls = static_cast<UA_String *>(UA_Array_new(1, &UA_TYPES[UA_TYPES_STRING]));
    if(config->serverUrls == nullptr)
        throw std::bad_alloc();
    config->serverUrlsSize = 1;
    const auto url =
        "opc.tcp://" + options.listenAddress + ":" + std::to_string(options.port);
    const UA_String sourceUrl = UA_STRING(const_cast<char *>(url.c_str()));
    requireGood(UA_String_copy(&sourceUrl, &config->serverUrls[0]), "set server URL");
    for(std::size_t index = 0; index < config->endpointsSize; ++index) {
        UA_String_clear(&config->endpoints[index].endpointUrl);
        requireGood(UA_String_copy(&config->serverUrls[0],
                                   &config->endpoints[index].endpointUrl),
                    "set endpoint URL");
    }
}

} // namespace

int main(int argc, char **argv) {
    std::signal(SIGINT, stopHandler);
    std::signal(SIGTERM, stopHandler);
    try {
        const Options options = parseOptions(argc, argv);
#if IDP_ENABLE_HTTP_SOURCE
        if(curl_global_init(CURL_GLOBAL_DEFAULT) != CURLE_OK)
            throw std::runtime_error("curl global initialization failed");
#endif

        const std::string initialBody = loadSnapshot(options);
        const Json initialRows = Json::parse(initialBody);
        if(!initialRows.is_array() || initialRows.size() < options.expectedPoints)
            throw std::runtime_error("initial canonical snapshot failed the point-count gate");

        UA_ByteString certificate = loadFile(options.certificate);
        UA_ByteString privateKey = loadFile(options.privateKey);
        UA_ByteString trustCertificate = loadFile(options.trustCertificate);
        UA_Server *server = UA_Server_new();
        if(server == nullptr)
            throw std::bad_alloc();
        UA_ServerConfig *config = UA_Server_getConfig(server);
        const auto configResult = UA_ServerConfig_setDefaultWithSecureSecurityPolicies(
            config, static_cast<UA_UInt16>(options.port), &certificate, &privateKey,
            &trustCertificate, 1, nullptr, 0, nullptr, 0);
        requireGood(configResult, "configure secure server");
        configureReadOnlyCertificateAccess(config, &certificate);
        UA_ByteString_clear(&certificate);
        UA_ByteString_clear(&privateKey);
        UA_ByteString_clear(&trustCertificate);
        setApplicationIdentity(config, options);
        setServerUrl(config, options);

        AddressSpace addressSpace(server, options);
        const auto initialCount = addressSpace.sync(initialBody);
        if(initialCount < options.expectedPoints)
            throw std::runtime_error("address-space initialization failed the point-count gate");

        // The optional local push channel is disabled by default.
        // Enable it only for an explicitly configured trusted source.
        std::optional<InteractionPushReceiver> interactionPush;
        if(options.pushPort != 0)
            interactionPush.emplace(options.pushPort);

        requireGood(UA_Server_run_startup(server), "start server");
        std::cout << "IDP_OPEN62541_RUNNING port=" << options.port
                  << " points=" << initialCount
                  << " security=Basic256Sha256/SignAndEncrypt identity=Certificate";
        if(interactionPush.has_value())
            std::cout << " interaction_push_port=" << options.pushPort;
        std::cout << std::endl;

        SnapshotState state;
        {
            std::lock_guard lock(state.mutex);
            state.body = initialBody;
            state.generation = 1;
            state.lastSuccess = SteadyClock::now();
            state.hasSuccess = true;
        }
        std::atomic<bool> stopWorker = false;
        std::thread worker(snapshotWorker, std::cref(options), std::ref(state),
                           std::ref(stopWorker));
        std::uint64_t appliedGeneration = 1;
        bool backendUnavailable = false;
        UA_Int64 serverHeartbeat = 0;
        auto nextServerHeartbeat = SteadyClock::now();
        while(running != 0) {
            UA_Server_run_iterate(server, false);
            if(interactionPush.has_value()) {
                Json pushedRows;
                if(interactionPush->pop(pushedRows)) {
                    try {
                        const auto pushedCount = addressSpace.sync(pushedRows.dump());
                        std::cout << "IDP_INTERACTION_PUSH_APPLIED points=" << pushedCount
                                  << " accepted=" << interactionPush->accepted()
                                  << " replaced=" << interactionPush->replaced() << std::endl;
                    } catch(const std::exception &pushError) {
                        std::cerr << "interaction push apply failed: " << pushError.what() << '\n';
                    }
                }
            }
            const auto now = SteadyClock::now();
            if(now >= nextServerHeartbeat) {
                addressSpace.writeServerHeartbeat(++serverHeartbeat);
                nextServerHeartbeat = now + std::chrono::seconds(1);
            }
            std::string body;
            std::string error;
            std::uint64_t generation = 0;
            SteadyClock::time_point lastSuccess{};
            bool hasSuccess = false;
            {
                std::lock_guard lock(state.mutex);
                generation = state.generation;
                if(generation != appliedGeneration)
                    body = state.body;
                error = state.error;
                lastSuccess = state.lastSuccess;
                hasSuccess = state.hasSuccess;
            }
            if(generation != appliedGeneration && !body.empty()) {
                try {
                    addressSpace.sync(body);
                    appliedGeneration = generation;
                    backendUnavailable = false;
                } catch(const std::exception &syncError) {
                    std::cerr << "snapshot sync failed: " << syncError.what() << '\n';
                }
            }
            if(hasSuccess && now - lastSuccess > std::chrono::seconds(3) &&
               !backendUnavailable) {
                addressSpace.markBackendUnavailable();
                backendUnavailable = true;
                std::cerr << "current-state source stale; values marked BadNoCommunication: " << error
                          << '\n';
            }
            std::this_thread::sleep_for(std::chrono::milliseconds(5));
        }
        stopWorker.store(true);
        worker.join();
        UA_Server_run_shutdown(server);
        UA_Server_delete(server);
#if IDP_ENABLE_HTTP_SOURCE
        curl_global_cleanup();
#endif
        return EXIT_SUCCESS;
    } catch(const std::exception &error) {
        std::cerr << "IDP open62541 fatal: " << error.what() << '\n';
#if IDP_ENABLE_HTTP_SOURCE
        curl_global_cleanup();
#endif
        return EXIT_FAILURE;
    }
}
