#import "AssessmentBridge.h"
#import <IOKit/IOKitLib.h>
#include <napi.h>
#include <mutex>
#include <string>

// Structure to pass event data from Objective-C to Node-API main thread
struct AssessmentEventData {
    std::string eventType;
    std::string stateStr;
    std::string errorMessage;
    std::string errorDomain;
    int errorCode;
    std::string timestamp;
};

// Global singleton state for single assessment session enforcement
static std::mutex g_sessionMutex;
static AEAssessmentSession *g_currentSession = nil;
static AssessmentSessionDelegateWrapper *g_delegateWrapper = nil;
static AEBridgeState g_currentState = AEBridgeStateIdle;
static napi_threadsafe_function g_tsfn = nullptr;
#ifdef AAC_ENABLE_TEST_SIMULATION
static bool g_simulatedSession = false;
#endif

static const char* StateToString(AEBridgeState state) {
    switch (state) {
        case AEBridgeStateIdle: return "IDLE";
        case AEBridgeStateStarting: return "STARTING";
        case AEBridgeStateActive: return "ACTIVE";
        case AEBridgeStateFailed: return "FAILED";
        case AEBridgeStateInterrupted: return "INTERRUPTED";
        case AEBridgeStateEnding: return "ENDING";
        case AEBridgeStateEnded: return "ENDED";
        default: return "UNKNOWN";
    }
}

static std::string GetCurrentISOTimestamp() {
    NSDateFormatter *formatter = [[NSDateFormatter alloc] init];
    [formatter setDateFormat:@"yyyy-MM-dd'T'HH:mm:ss.SSS'Z'"];
    [formatter setTimeZone:[NSTimeZone timeZoneWithAbbreviation:@"UTC"]];
    NSString *isoStr = [formatter stringFromDate:[NSDate date]];
    return [isoStr UTF8String] ?: "";
}

// Callback invoked on the Node.js main thread by napi_threadsafe_function
static void CallJsCallback(napi_env env, napi_value js_callback, void* context, void* data) {
    if (data == nullptr) return;
    AssessmentEventData* eventData = static_cast<AssessmentEventData*>(data);

    if (env != nullptr && js_callback != nullptr) {
        napi_handle_scope scope;
        if (napi_open_handle_scope(env, &scope) == napi_ok) {
            napi_value eventObj;
            if (napi_create_object(env, &eventObj) == napi_ok) {
                napi_value eventTypeVal, typeVal, stateVal, timeVal;
                napi_create_string_utf8(env, eventData->eventType.c_str(), NAPI_AUTO_LENGTH, &eventTypeVal);
                napi_create_string_utf8(env, eventData->eventType.c_str(), NAPI_AUTO_LENGTH, &typeVal);
                napi_create_string_utf8(env, eventData->stateStr.c_str(), NAPI_AUTO_LENGTH, &stateVal);
                napi_create_string_utf8(env, eventData->timestamp.c_str(), NAPI_AUTO_LENGTH, &timeVal);

                napi_set_named_property(env, eventObj, "event", eventTypeVal);
                napi_set_named_property(env, eventObj, "type", typeVal);
                napi_set_named_property(env, eventObj, "state", stateVal);
                napi_set_named_property(env, eventObj, "timestamp", timeVal);

                if (!eventData->errorMessage.empty()) {
                    napi_value errVal, codeVal, domVal;
                    napi_create_string_utf8(env, eventData->errorMessage.c_str(), NAPI_AUTO_LENGTH, &errVal);
                    napi_create_int32(env, eventData->errorCode, &codeVal);
                    napi_create_string_utf8(env, eventData->errorDomain.c_str(), NAPI_AUTO_LENGTH, &domVal);

                    napi_set_named_property(env, eventObj, "error", errVal);
                    napi_set_named_property(env, eventObj, "code", codeVal);
                    napi_set_named_property(env, eventObj, "domain", domVal);
                }

                napi_value global;
                if (napi_get_global(env, &global) == napi_ok) {
                    napi_call_function(env, global, js_callback, 1, &eventObj, nullptr);
                }
            }
            napi_close_handle_scope(env, scope);
        }
    }

    delete eventData;
}

@implementation AssessmentSessionDelegateWrapper {
    napi_threadsafe_function _tsfn;
    BOOL _isCleanedUp;
}

- (nonnull instancetype)initWithThreadSafeFunction:(nonnull napi_threadsafe_function)tsfn {
    self = [super init];
    if (self) {
        _tsfn = tsfn;
        _isCleanedUp = NO;
        _currentState = AEBridgeStateIdle;
        _lastErrorCode = 0;
        _lastErrorMessage = nil;
        _lastErrorDomain = nil;
    }
    return self;
}

- (void)cleanup {
    _isCleanedUp = YES;
    _tsfn = nullptr;
}

- (void)dispatchNativeEvent:(nonnull NSString *)eventType
                    payload:(nonnull NSDictionary<NSString *, id> *)payload {
    AssessmentEventData *data = new AssessmentEventData();
    data->eventType = [eventType UTF8String] ?: "unknown";
    data->stateStr = StateToString(_currentState);
    data->timestamp = GetCurrentISOTimestamp();

    if (payload[@"error"]) {
        data->errorMessage = [payload[@"error"] UTF8String] ?: "";
    }
    if (payload[@"code"]) {
        data->errorCode = [payload[@"code"] intValue];
    } else {
        data->errorCode = 0;
    }
    if (payload[@"domain"]) {
        data->errorDomain = [payload[@"domain"] UTF8String] ?: "";
    }

    if (!_isCleanedUp && _tsfn != nullptr) {
        napi_status status = napi_call_threadsafe_function(_tsfn, data, napi_tsfn_blocking);
        if (status != napi_ok) {
            delete data;
        }
    } else {
        delete data;
    }
}

#pragma mark - AEAssessmentSessionDelegate Implementation

- (void)assessmentSessionDidBegin:(AEAssessmentSession *)session {
    std::lock_guard<std::mutex> lock(g_sessionMutex);
    g_currentState = AEBridgeStateActive;
    _currentState = AEBridgeStateActive;

    [self dispatchNativeEvent:@"didBegin" payload:@{}];
}

- (void)assessmentSession:(AEAssessmentSession *)session failedToBeginWithError:(NSError *)error {
    std::lock_guard<std::mutex> lock(g_sessionMutex);
    g_currentState = AEBridgeStateFailed;
    _currentState = AEBridgeStateFailed;
    _lastErrorCode = error.code;
    _lastErrorMessage = error.localizedDescription;
    _lastErrorDomain = error.domain;

    g_currentSession = nil;

    [self dispatchNativeEvent:@"failedToBegin" payload:@{
        @"error": error.localizedDescription ?: @"Assessment session failed to begin",
        @"code": @(error.code),
        @"domain": error.domain ?: @"AEAssessmentErrorDomain"
    }];
}

- (void)assessmentSession:(AEAssessmentSession *)session wasInterruptedWithError:(NSError *)error {
    std::lock_guard<std::mutex> lock(g_sessionMutex);
    g_currentState = AEBridgeStateInterrupted;
    _currentState = AEBridgeStateInterrupted;
    _lastErrorCode = error.code;
    _lastErrorMessage = error.localizedDescription;
    _lastErrorDomain = error.domain;

    [self dispatchNativeEvent:@"interrupted" payload:@{
        @"error": error.localizedDescription ?: @"Assessment session was interrupted",
        @"code": @(error.code),
        @"domain": error.domain ?: @"AEAssessmentErrorDomain"
    }];
}

- (void)assessmentSessionDidEnd:(AEAssessmentSession *)session {
    std::lock_guard<std::mutex> lock(g_sessionMutex);
    g_currentState = AEBridgeStateEnded;
    _currentState = AEBridgeStateEnded;
    g_currentSession = nil;

    [self dispatchNativeEvent:@"didEnd" payload:@{}];
}

@end

#pragma mark - Node-API Exported Functions

// 1. initBridge(callback: (event: any) => void) -> object
static Napi::Value InitBridge(const Napi::CallbackInfo& info) {
    Napi::Env env = info.Env();

    if (info.Length() < 1 || !info[0].IsFunction()) {
        Napi::TypeError::New(env, "Expected a callback function for assessment lifecycle events").ThrowAsJavaScriptException();
        return env.Null();
    }

    std::lock_guard<std::mutex> lock(g_sessionMutex);

    if (g_tsfn != nullptr) {
        napi_release_threadsafe_function(g_tsfn, napi_tsfn_release);
        g_tsfn = nullptr;
    }

    napi_value async_name;
    napi_create_string_utf8(env, "AEAssessmentSessionCallback", NAPI_AUTO_LENGTH, &async_name);

    napi_status status = napi_create_threadsafe_function(
        env,
        info[0],
        nullptr,
        async_name,
        0, // unlimited queue
        1, // initial thread count
        nullptr,
        nullptr,
        nullptr,
        CallJsCallback,
        &g_tsfn
    );

    if (status != napi_ok) {
        Napi::Error::New(env, "Failed to create threadsafe callback function for native assessment bridge").ThrowAsJavaScriptException();
        return env.Null();
    }

    // Unref so the threadsafe function does not hold the Node.js event loop open indefinitely
    napi_unref_threadsafe_function(env, g_tsfn);

    g_delegateWrapper = [[AssessmentSessionDelegateWrapper alloc] initWithThreadSafeFunction:g_tsfn];
    g_currentState = AEBridgeStateIdle;

    Napi::Object result = Napi::Object::New(env);
    result.Set("success", Napi::Boolean::New(env, true));
    result.Set("state", Napi::String::New(env, "IDLE"));
    return result;
}

static std::string GetPlatformDeviceUUID() {
    io_service_t platformExpert = IOServiceGetMatchingService(0, IOServiceMatching("IOPlatformExpertDevice"));
    if (!platformExpert) {
        return "mac-device-unknown";
    }
    CFTypeRef uuidRef = IORegistryEntryCreateCFProperty(platformExpert, CFSTR(kIOPlatformUUIDKey), kCFAllocatorDefault, 0);
    IOObjectRelease(platformExpert);
    if (!uuidRef) {
        return "mac-device-unknown";
    }
    NSString *uuidStr = (__bridge_transfer NSString *)uuidRef;
    return [uuidStr UTF8String] ?: "mac-device-unknown";
}

// Native Cryptographic Device-Bound Key Management (ECDSA P-256)
static NSString *const kDeviceKeyTag = @"org.university.examclient.deviceattestation";
static SecKeyRef g_deviceSigningKey = NULL;
static SecKeyRef g_cachedDeviceKey = NULL;
static bool g_isHardwareBacked = false;
static bool g_isSecureEnclave = false;
static std::string g_keyDiagnosticMessage = "";
static std::mutex g_cryptoMutex;

static SecKeyRef GetOrGenerateDeviceKey() {
    std::lock_guard<std::mutex> lock(g_cryptoMutex);
    if (g_deviceSigningKey != NULL) {
        return g_deviceSigningKey;
    }

    NSData *tagData = [kDeviceKeyTag dataUsingEncoding:NSUTF8StringEncoding];

    // 1. Try to find existing persistent key in macOS Keychain
    NSDictionary *query = @{
        (id)kSecClass: (id)kSecClassKey,
        (id)kSecAttrKeyType: (id)kSecAttrKeyTypeECSECPrimeRandom,
        (id)kSecAttrApplicationTag: tagData,
        (id)kSecReturnRef: @YES
    };
    SecKeyRef existingKey = NULL;
    OSStatus status = SecItemCopyMatching((__bridge CFDictionaryRef)query, (CFTypeRef *)&existingKey);
    if (status == errSecSuccess && existingKey != NULL) {
        g_deviceSigningKey = existingKey;
        g_isHardwareBacked = true;
        g_isSecureEnclave = true;
        g_keyDiagnosticMessage = "Loaded persistent Secure Enclave key from macOS Keychain.";
        return g_deviceSigningKey;
    }

    // 2. Try to generate a persistent Secure Enclave key
    CFErrorRef seError = NULL;
    SecAccessControlRef access = SecAccessControlCreateWithFlags(
        kCFAllocatorDefault,
        kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
        kSecAccessControlPrivateKeyUsage,
        &seError
    );

    if (access) {
        NSDictionary *seAttrs = @{
            (id)kSecAttrTokenID: (id)kSecAttrTokenIDSecureEnclave,
            (id)kSecAttrKeyType: (id)kSecAttrKeyTypeECSECPrimeRandom,
            (id)kSecAttrKeySizeInBits: @256,
            (id)kSecPrivateKeyAttrs: @{
                (id)kSecAttrIsPermanent: @YES,
                (id)kSecAttrApplicationTag: tagData,
                (id)kSecAttrAccessControl: (__bridge_transfer id)access
            }
        };

        SecKeyRef seKey = SecKeyCreateRandomKey((__bridge CFDictionaryRef)seAttrs, &seError);
        if (seKey) {
            g_deviceSigningKey = seKey;
            g_isHardwareBacked = true;
            g_isSecureEnclave = true;
            g_keyDiagnosticMessage = "Successfully generated persistent hardware Secure Enclave key.";
            return g_deviceSigningKey;
        }
    }

    NSString *seErrStr = seError ? (__bridge_transfer NSString *)CFErrorCopyDescription(seError) : [NSString stringWithFormat:@"OSStatus %d", (int)status];

#ifndef AAC_ENABLE_TEST_SIMULATION
    // In production: Fail closed. Do NOT silently fall back to software or embedded keys.
    g_keyDiagnosticMessage = [NSString stringWithFormat:@"Secure Enclave hardware key generation unavailable or missing keychain-access-groups entitlement (%@). Production lockdown fails closed.", seErrStr].UTF8String;
    NSLog(@"[NativeAssessment] CRITICAL: %s", g_keyDiagnosticMessage.c_str());
    return NULL;
#else
    // In Development / Test builds:
    // On Apple Silicon, kSecAttrIsPermanent: @NO executes on the real hardware Secure Enclave in-memory.
    CFErrorRef testSeError = NULL;
    NSDictionary *testSeAttrs = @{
        (id)kSecAttrTokenID: (id)kSecAttrTokenIDSecureEnclave,
        (id)kSecAttrKeyType: (id)kSecAttrKeyTypeECSECPrimeRandom,
        (id)kSecAttrKeySizeInBits: @256,
        (id)kSecPrivateKeyAttrs: @{
            (id)kSecAttrIsPermanent: @NO
        }
    };
    SecKeyRef testSeKey = SecKeyCreateRandomKey((__bridge CFDictionaryRef)testSeAttrs, &testSeError);
    if (testSeKey) {
        g_deviceSigningKey = testSeKey;
        g_isHardwareBacked = true;
        g_isSecureEnclave = true;
        g_keyDiagnosticMessage = "Apple Silicon hardware Secure Enclave active (in-memory test mode, persistent Keychain storage requires Step 3 entitlement).";
        return g_deviceSigningKey;
    }

    // Fallback for non-SE virtualized test environments
    CFErrorRef ecError = NULL;
    NSDictionary *ecAttrs = @{
        (id)kSecAttrKeyType: (id)kSecAttrKeyTypeECSECPrimeRandom,
        (id)kSecAttrKeySizeInBits: @256,
        (id)kSecPrivateKeyAttrs: @{
            (id)kSecAttrIsPermanent: @NO
        }
    };
    SecKeyRef ecKey = SecKeyCreateRandomKey((__bridge CFDictionaryRef)ecAttrs, &ecError);
    if (ecKey) {
        g_deviceSigningKey = ecKey;
        g_isHardwareBacked = false;
        g_isSecureEnclave = false;
        g_keyDiagnosticMessage = "Standard ECDSA P-256 key active (Secure Enclave unsupported on this hardware/VM; test simulation mode only).";
        return g_deviceSigningKey;
    }

    g_keyDiagnosticMessage = "Failed to generate any native signing key.";
    return NULL;
#endif
}

static SecKeyRef GetActiveSigningKey() {
    SecKeyRef key = GetOrGenerateDeviceKey();
    if (key != NULL && g_cachedDeviceKey == NULL) {
        std::lock_guard<std::mutex> lock(g_cryptoMutex);
        if (g_cachedDeviceKey == NULL && g_deviceSigningKey != NULL) {
            g_cachedDeviceKey = (SecKeyRef)CFRetain(g_deviceSigningKey);
        }
    }
    return key;
}

// Cleanup Bridge
static Napi::Value CleanupBridge(const Napi::CallbackInfo& info) {
    Napi::Env env = info.Env();
    std::lock_guard<std::mutex> lock(g_sessionMutex);

    if (g_currentSession != nil) {
        @try {
            [g_currentSession end];
        } @catch (...) {}
        g_currentSession = nil;
    }

    if (g_delegateWrapper != nil) {
        [g_delegateWrapper cleanup];
        g_delegateWrapper = nil;
    }

    if (g_tsfn != nullptr) {
        napi_release_threadsafe_function(g_tsfn, napi_tsfn_release);
        g_tsfn = nullptr;
    }

    {
        std::lock_guard<std::mutex> cryptoLock(g_cryptoMutex);
        if (g_deviceSigningKey != NULL) {
            CFRelease(g_deviceSigningKey);
            g_deviceSigningKey = NULL;
        }
        if (g_cachedDeviceKey != NULL) {
            CFRelease(g_cachedDeviceKey);
            g_cachedDeviceKey = NULL;
        }
    }

    g_currentState = AEBridgeStateEnded;
#ifdef AAC_ENABLE_TEST_SIMULATION
    g_simulatedSession = false;
#endif
    return Napi::Boolean::New(env, true);
}

// 2. startAssessment(options?: object) -> object
static Napi::Value StartAssessment(const Napi::CallbackInfo& info) {
    Napi::Env env = info.Env();
    std::lock_guard<std::mutex> lock(g_sessionMutex);

    Napi::Object response = Napi::Object::New(env);

    if (g_currentState == AEBridgeStateActive) {
        response.Set("success", Napi::Boolean::New(env, false));
        response.Set("error", Napi::String::New(env, "Assessment session is already ACTIVE. Concurrent sessions are forbidden."));
        response.Set("state", Napi::String::New(env, StateToString(g_currentState)));
        return response;
    }

    if (g_currentState == AEBridgeStateStarting) {
        response.Set("success", Napi::Boolean::New(env, false));
        response.Set("error", Napi::String::New(env, "Assessment session is already in STARTING state."));
        response.Set("state", Napi::String::New(env, StateToString(g_currentState)));
        return response;
    }

    if (!g_delegateWrapper) {
        response.Set("success", Napi::Boolean::New(env, false));
        response.Set("error", Napi::String::New(env, "Bridge delegate not initialized. Call initBridge first."));
        response.Set("state", Napi::String::New(env, "UNINITIALIZED"));
        return response;
    }

    @try {
        g_currentState = AEBridgeStateStarting;
        g_delegateWrapper.currentState = AEBridgeStateStarting;

        // Initialize public Apple AEAssessmentConfiguration
        AEAssessmentConfiguration *config = [[AEAssessmentConfiguration alloc] init];

        // Instantiate Apple AEAssessmentSession
        g_currentSession = [[AEAssessmentSession alloc] initWithConfiguration:config];
        g_currentSession.delegate = g_delegateWrapper;

        // Begin the session asynchronously
        [g_currentSession begin];

        response.Set("success", Napi::Boolean::New(env, true));
        response.Set("state", Napi::String::New(env, "STARTING"));
        return response;
    } @catch (NSException *exception) {
        g_currentState = AEBridgeStateFailed;
        g_currentSession = nil;

        response.Set("success", Napi::Boolean::New(env, false));
        response.Set("error", Napi::String::New(env, [exception.reason UTF8String] ?: "Native exception during session initialization"));
        response.Set("state", Napi::String::New(env, "FAILED"));
        return response;
    }
}

// 3. stopAssessment() -> object
static Napi::Value StopAssessment(const Napi::CallbackInfo& info) {
    Napi::Env env = info.Env();
    std::lock_guard<std::mutex> lock(g_sessionMutex);

    Napi::Object response = Napi::Object::New(env);

    if (!g_currentSession || g_currentState == AEBridgeStateIdle || g_currentState == AEBridgeStateEnded) {
        g_currentState = AEBridgeStateEnded;
        response.Set("success", Napi::Boolean::New(env, true));
        response.Set("state", Napi::String::New(env, "ENDED"));
        response.Set("message", Napi::String::New(env, "No active assessment session to stop."));
        return response;
    }

    @try {
        g_currentState = AEBridgeStateEnding;
        if (g_delegateWrapper) {
            g_delegateWrapper.currentState = AEBridgeStateEnding;
        }

        [g_currentSession end];
        // Note: assessmentSessionDidEnd: delegate will set g_currentState to AEBridgeStateEnded

        response.Set("success", Napi::Boolean::New(env, true));
        response.Set("state", Napi::String::New(env, "ENDING"));
        return response;
    } @catch (NSException *exception) {
        g_currentState = AEBridgeStateEnded;
        g_currentSession = nil;

        response.Set("success", Napi::Boolean::New(env, false));
        response.Set("error", Napi::String::New(env, [exception.reason UTF8String] ?: "Native exception during session termination"));
        response.Set("state", Napi::String::New(env, "ENDED"));
        return response;
    }
}

// 4. isAssessmentActive() -> boolean
static Napi::Value IsAssessmentActive(const Napi::CallbackInfo& info) {
    Napi::Env env = info.Env();
    std::lock_guard<std::mutex> lock(g_sessionMutex);

#ifdef AAC_ENABLE_TEST_SIMULATION
    bool active = (g_simulatedSession || (g_currentSession != nil && [g_currentSession isActive])) && g_currentState == AEBridgeStateActive;
#else
    bool active = (g_currentSession != nil && [g_currentSession isActive] && g_currentState == AEBridgeStateActive);
#endif
    return Napi::Boolean::New(env, active);
}

// 5. getAssessmentState() -> object
static Napi::Value GetAssessmentState(const Napi::CallbackInfo& info) {
    Napi::Env env = info.Env();
    std::lock_guard<std::mutex> lock(g_sessionMutex);

#ifdef AAC_ENABLE_TEST_SIMULATION
    bool active = (g_simulatedSession || (g_currentSession != nil && [g_currentSession isActive])) && g_currentState == AEBridgeStateActive;
    bool hasSession = (g_currentSession != nil || g_simulatedSession);
#else
    bool active = (g_currentSession != nil && [g_currentSession isActive] && g_currentState == AEBridgeStateActive);
    bool hasSession = (g_currentSession != nil);
#endif

    Napi::Object result = Napi::Object::New(env);
    result.Set("state", Napi::String::New(env, StateToString(g_currentState)));
    result.Set("isActive", Napi::Boolean::New(env, active));
    result.Set("hasSession", Napi::Boolean::New(env, hasSession));

    if (g_delegateWrapper && g_delegateWrapper.lastErrorMessage) {
        result.Set("lastError", Napi::String::New(env, [g_delegateWrapper.lastErrorMessage UTF8String]));
        result.Set("lastErrorCode", Napi::Number::New(env, g_delegateWrapper.lastErrorCode));
        if (g_delegateWrapper.lastErrorDomain) {
            result.Set("lastErrorDomain", Napi::String::New(env, [g_delegateWrapper.lastErrorDomain UTF8String]));
        }
    } else {
        result.Set("lastError", env.Null());
        result.Set("lastErrorCode", Napi::Number::New(env, 0));
    }

    return result;
}

// 6. getAttestationPublicKey() -> object
// Exports ONLY the public key. Private key is never returned or accessible to JavaScript.
static Napi::Value GetAttestationPublicKey(const Napi::CallbackInfo& info) {
    Napi::Env env = info.Env();
    SecKeyRef privKey = GetActiveSigningKey();
    if (!privKey) {
        Napi::Object failResult = Napi::Object::New(env);
        failResult.Set("success", Napi::Boolean::New(env, false));
        failResult.Set("error", Napi::String::New(env, g_keyDiagnosticMessage.empty() ? "Native signing key is not available" : g_keyDiagnosticMessage.c_str()));
        failResult.Set("deviceId", Napi::String::New(env, GetPlatformDeviceUUID().c_str()));
        failResult.Set("isSecureEnclave", Napi::Boolean::New(env, false));
        failResult.Set("isHardwareBacked", Napi::Boolean::New(env, false));
        return failResult;
    }

    SecKeyRef pubKey = SecKeyCopyPublicKey(privKey);
    if (!pubKey) {
        Napi::Error::New(env, "Failed to copy public key from native signing key").ThrowAsJavaScriptException();
        return env.Null();
    }

    CFErrorRef error = NULL;
    CFDataRef pubData = SecKeyCopyExternalRepresentation(pubKey, &error);
    CFRelease(pubKey);
    if (!pubData) {
        Napi::Error::New(env, "Failed to export public key external representation").ThrowAsJavaScriptException();
        return env.Null();
    }

    NSData *nsPub = (__bridge NSData*)pubData;
    const unsigned char *bytes = (const unsigned char *)[nsPub bytes];
    NSUInteger length = [nsPub length];
    NSMutableString *hexString = [NSMutableString stringWithCapacity:(length * 2)];
    for (NSUInteger i = 0; i < length; ++i) {
        [hexString appendFormat:@"%02x", bytes[i]];
    }
    CFRelease(pubData);

    Napi::Object result = Napi::Object::New(env);
    result.Set("success", Napi::Boolean::New(env, true));
    result.Set("publicKey", Napi::String::New(env, [hexString UTF8String]));
    result.Set("deviceId", Napi::String::New(env, GetPlatformDeviceUUID().c_str()));
    result.Set("keyId", Napi::String::New(env, "mac-device-se-p256"));
    result.Set("algorithm", Napi::String::New(env, "ECDSA_P256_SHA256"));
    result.Set("isSecureEnclave", Napi::Boolean::New(env, g_isSecureEnclave));
    result.Set("isHardwareBacked", Napi::Boolean::New(env, g_isHardwareBacked));
    result.Set("diagnostic", Napi::String::New(env, g_keyDiagnosticMessage.c_str()));
    return result;
}

// 7. generateNativeAttestation(challenge: object) -> object
// Derives AAC security state internally. Refuses to sign unless AAC is genuinely ACTIVE.
static Napi::Value GenerateNativeAttestation(const Napi::CallbackInfo& info) {
    Napi::Env env = info.Env();

    if (info.Length() < 1 || !info[0].IsObject()) {
        Napi::TypeError::New(env, "Expected challenge object containing nonce, user_id, and exam_id").ThrowAsJavaScriptException();
        return env.Null();
    }

    Napi::Object challenge = info[0].As<Napi::Object>();
    if (!challenge.Has("nonce") || !challenge.Get("nonce").IsString()) {
        Napi::TypeError::New(env, "Challenge must contain a valid string nonce").ThrowAsJavaScriptException();
        return env.Null();
    }

    std::string nonce = challenge.Get("nonce").As<Napi::String>().Utf8Value();
    int64_t userId = 0;
    int64_t examId = 0;
    if (challenge.Has("user_id")) {
        userId = challenge.Get("user_id").ToNumber().Int64Value();
    }
    if (challenge.Has("exam_id")) {
        examId = challenge.Get("exam_id").ToNumber().Int64Value();
    }

    int64_t timestamp = (int64_t)time(NULL);
    if (challenge.Has("timestamp")) {
        int64_t providedTs = challenge.Get("timestamp").ToNumber().Int64Value();
        if (providedTs > 0 && labs(timestamp - providedTs) < 300) {
            timestamp = providedTs;
        }
    }

    std::lock_guard<std::mutex> lock(g_sessionMutex);

    // Derives AAC active status directly from OS session state — NEVER trusts renderer inputs
#ifdef AAC_ENABLE_TEST_SIMULATION
    bool active = (g_simulatedSession || (g_currentSession != nil && [g_currentSession isActive])) && g_currentState == AEBridgeStateActive;
#else
    bool active = (g_currentSession != nil && [g_currentSession isActive] && g_currentState == AEBridgeStateActive);
#endif

    if (!active || g_currentState != AEBridgeStateActive) {
        Napi::Object failResp = Napi::Object::New(env);
        failResp.Set("success", Napi::Boolean::New(env, false));
        failResp.Set("error", Napi::String::New(env, "Native assessment session is not in ACTIVE state. Attestation signature refused."));
        failResp.Set("state", Napi::String::New(env, StateToString(g_currentState)));
        failResp.Set("isActive", Napi::Boolean::New(env, false));
        return failResp;
    }

    SecKeyRef privKey = GetActiveSigningKey();
    if (!privKey) {
        Napi::Object failResp = Napi::Object::New(env);
        failResp.Set("success", Napi::Boolean::New(env, false));
        failResp.Set("error", Napi::String::New(env, g_keyDiagnosticMessage.empty() ? "Native signing key is unavailable." : g_keyDiagnosticMessage.c_str()));
        failResp.Set("state", Napi::String::New(env, StateToString(g_currentState)));
        failResp.Set("isActive", Napi::Boolean::New(env, false));
        return failResp;
    }

    // Deterministic canonical serialization
    std::string clientId = "desktop-exam-client-mac-v1";
    std::string canonicalMessage = "aac_attestation:v1:" + nonce + ":" +
                                   std::to_string(userId) + ":" +
                                   std::to_string(examId) + ":" +
                                   StateToString(g_currentState) + ":1:" +
                                   std::to_string(timestamp) + ":" + clientId;

    NSData *msgData = [NSData dataWithBytes:canonicalMessage.data() length:canonicalMessage.size()];
    CFErrorRef signError = NULL;
    CFDataRef sigData = SecKeyCreateSignature(
        privKey,
        kSecKeyAlgorithmECDSASignatureMessageX962SHA256,
        (__bridge CFDataRef)msgData,
        &signError
    );

    if (!sigData) {
        NSString *errDesc = signError ? (__bridge_transfer NSString*)CFErrorCopyDescription(signError) : @"Native ECDSA signing failed";
        Napi::Object failResp = Napi::Object::New(env);
        failResp.Set("success", Napi::Boolean::New(env, false));
        failResp.Set("error", Napi::String::New(env, [errDesc UTF8String]));
        failResp.Set("state", Napi::String::New(env, StateToString(g_currentState)));
        failResp.Set("isActive", Napi::Boolean::New(env, false));
        return failResp;
    }

    NSData *sigNsData = (__bridge NSData*)sigData;
    NSString *sigBase64 = [sigNsData base64EncodedStringWithOptions:0];
    CFRelease(sigData);

    // Export public key for inclusion in attestation
    SecKeyRef pubKey = SecKeyCopyPublicKey(privKey);
    CFDataRef pubData = SecKeyCopyExternalRepresentation(pubKey, NULL);
    CFRelease(pubKey);

    NSData *pubNsData = (__bridge NSData*)pubData;
    const unsigned char *pubBytes = (const unsigned char *)[pubNsData bytes];
    NSUInteger pubLen = [pubNsData length];
    NSMutableString *pubHex = [NSMutableString stringWithCapacity:(pubLen * 2)];
    for (NSUInteger i = 0; i < pubLen; ++i) {
        [pubHex appendFormat:@"%02x", pubBytes[i]];
    }
    CFRelease(pubData);

    Napi::Object successResp = Napi::Object::New(env);
    successResp.Set("success", Napi::Boolean::New(env, true));
    successResp.Set("signature", Napi::String::New(env, [sigBase64 UTF8String]));
    successResp.Set("publicKey", Napi::String::New(env, [pubHex UTF8String]));
    successResp.Set("deviceId", Napi::String::New(env, GetPlatformDeviceUUID().c_str()));
    successResp.Set("keyId", Napi::String::New(env, "mac-device-se-p256"));
    successResp.Set("canonicalMessage", Napi::String::New(env, canonicalMessage.c_str()));
    successResp.Set("timestamp", Napi::Number::New(env, timestamp));
    successResp.Set("nativeState", Napi::String::New(env, StateToString(g_currentState)));
    successResp.Set("isActive", Napi::Boolean::New(env, true));
    successResp.Set("clientId", Napi::String::New(env, clientId.c_str()));
    successResp.Set("isSecureEnclave", Napi::Boolean::New(env, g_isSecureEnclave));
    successResp.Set("isHardwareBacked", Napi::Boolean::New(env, g_isHardwareBacked));
    return successResp;
}

#ifdef AAC_ENABLE_TEST_SIMULATION
// 8. rotateAttestationKeyForTesting() -> boolean
// Creates a new ephemeral EC keypair for negative/key-rotation test verification
static Napi::Value RotateAttestationKeyForTesting(const Napi::CallbackInfo& info) {
    Napi::Env env = info.Env();
    std::lock_guard<std::mutex> lock(g_cryptoMutex);
    if (g_deviceSigningKey != NULL) {
        CFRelease(g_deviceSigningKey);
        g_deviceSigningKey = NULL;
    }
    CFErrorRef error = NULL;
    NSDictionary *attributes = @{
        (id)kSecAttrKeyType: (id)kSecAttrKeyTypeECSECPrimeRandom,
        (id)kSecAttrKeySizeInBits: @256,
        (id)kSecPrivateKeyAttrs: @{
            (id)kSecAttrIsPermanent: @NO
        }
    };
    g_deviceSigningKey = SecKeyCreateRandomKey((__bridge CFDictionaryRef)attributes, &error);
    g_isHardwareBacked = false;
    g_isSecureEnclave = false;
    g_keyDiagnosticMessage = "Rotated test key (unregistered)";
    return Napi::Boolean::New(env, g_deviceSigningKey != NULL);
}

// 9. resetAttestationKeyForTesting() -> boolean
// Restores the approved device key
static Napi::Value ResetAttestationKeyForTesting(const Napi::CallbackInfo& info) {
    Napi::Env env = info.Env();
    std::lock_guard<std::mutex> lock(g_cryptoMutex);
    if (g_deviceSigningKey != NULL) {
        CFRelease(g_deviceSigningKey);
        g_deviceSigningKey = NULL;
    }
    if (g_cachedDeviceKey != NULL) {
        g_deviceSigningKey = (SecKeyRef)CFRetain(g_cachedDeviceKey);
        return Napi::Boolean::New(env, true);
    }
    return Napi::Boolean::New(env, false);
}

// simulateEventForTesting(eventName: string, payload?: object) -> boolean
// Available only for verified automated unit testing of state transitions in test builds
static Napi::Value SimulateEventForTesting(const Napi::CallbackInfo& info) {
    Napi::Env env = info.Env();
    std::lock_guard<std::mutex> lock(g_sessionMutex);

    if (info.Length() < 1 || !info[0].IsString()) {
        Napi::TypeError::New(env, "Expected event name string").ThrowAsJavaScriptException();
        return env.Null();
    }

    std::string eventName = info[0].As<Napi::String>().Utf8Value();
    NSString *nsEvent = [NSString stringWithUTF8String:eventName.c_str()];

    if (!g_delegateWrapper) {
        Napi::Error::New(env, "Delegate not initialized").ThrowAsJavaScriptException();
        return env.Null();
    }

    NSMutableDictionary *dict = [NSMutableDictionary dictionary];
    if (info.Length() > 1) {
        if (info[1].IsObject()) {
            Napi::Object opt = info[1].As<Napi::Object>();
            if (opt.Has("error") && opt.Get("error").IsString()) {
                dict[@"error"] = [NSString stringWithUTF8String:opt.Get("error").As<Napi::String>().Utf8Value().c_str()];
            }
            if (opt.Has("code") && opt.Get("code").IsNumber()) {
                dict[@"code"] = @(opt.Get("code").As<Napi::Number>().Int32Value());
            }
        } else if (info[1].IsString()) {
            dict[@"error"] = [NSString stringWithUTF8String:info[1].As<Napi::String>().Utf8Value().c_str()];
            if (info.Length() > 2 && info[2].IsNumber()) {
                dict[@"code"] = @(info[2].As<Napi::Number>().Int32Value());
            }
        }
    }

    if ([nsEvent isEqualToString:@"didBegin"]) {
        g_currentState = AEBridgeStateActive;
        g_delegateWrapper.currentState = AEBridgeStateActive;
        g_simulatedSession = true;
    } else if ([nsEvent isEqualToString:@"failedToBegin"]) {
        g_currentState = AEBridgeStateFailed;
        g_delegateWrapper.currentState = AEBridgeStateFailed;
        g_currentSession = nil;
        g_simulatedSession = false;
    } else if ([nsEvent isEqualToString:@"interrupted"]) {
        g_currentState = AEBridgeStateInterrupted;
        g_delegateWrapper.currentState = AEBridgeStateInterrupted;
        g_simulatedSession = false;
    } else if ([nsEvent isEqualToString:@"didEnd"]) {
        g_currentState = AEBridgeStateEnded;
        g_delegateWrapper.currentState = AEBridgeStateEnded;
        g_currentSession = nil;
        g_simulatedSession = false;
    } else if ([nsEvent isEqualToString:@"IDLE"]) {
        g_currentState = AEBridgeStateIdle;
        g_delegateWrapper.currentState = AEBridgeStateIdle;
        g_currentSession = nil;
        g_simulatedSession = false;
    } else if ([nsEvent isEqualToString:@"STARTING"]) {
        g_currentState = AEBridgeStateStarting;
        g_delegateWrapper.currentState = AEBridgeStateStarting;
        g_simulatedSession = false;
    } else if ([nsEvent isEqualToString:@"ENDING"]) {
        g_currentState = AEBridgeStateEnding;
        g_delegateWrapper.currentState = AEBridgeStateEnding;
        g_simulatedSession = false;
    }

    [g_delegateWrapper dispatchNativeEvent:nsEvent payload:dict];
    return Napi::Boolean::New(env, true);
}
#endif

// Module Initializer
Napi::Object Init(Napi::Env env, Napi::Object exports) {
    exports.Set(Napi::String::New(env, "initBridge"), Napi::Function::New(env, InitBridge));
    exports.Set(Napi::String::New(env, "cleanupBridge"), Napi::Function::New(env, CleanupBridge));
    exports.Set(Napi::String::New(env, "startAssessment"), Napi::Function::New(env, StartAssessment));
    exports.Set(Napi::String::New(env, "stopAssessment"), Napi::Function::New(env, StopAssessment));
    exports.Set(Napi::String::New(env, "isAssessmentActive"), Napi::Function::New(env, IsAssessmentActive));
    exports.Set(Napi::String::New(env, "getAssessmentState"), Napi::Function::New(env, GetAssessmentState));
    exports.Set(Napi::String::New(env, "getAttestationPublicKey"), Napi::Function::New(env, GetAttestationPublicKey));
    exports.Set(Napi::String::New(env, "generateNativeAttestation"), Napi::Function::New(env, GenerateNativeAttestation));
#ifdef AAC_ENABLE_TEST_SIMULATION
    exports.Set(Napi::String::New(env, "simulateEventForTesting"), Napi::Function::New(env, SimulateEventForTesting));
    exports.Set(Napi::String::New(env, "rotateAttestationKeyForTesting"), Napi::Function::New(env, RotateAttestationKeyForTesting));
    exports.Set(Napi::String::New(env, "resetAttestationKeyForTesting"), Napi::Function::New(env, ResetAttestationKeyForTesting));
#endif
    return exports;
}

NODE_API_MODULE(mac_assessment, Init)
