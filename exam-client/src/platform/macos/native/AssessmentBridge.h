#ifndef ASSESSMENT_BRIDGE_H
#define ASSESSMENT_BRIDGE_H

#import <Foundation/Foundation.h>
#import <AutomaticAssessmentConfiguration/AutomaticAssessmentConfiguration.h>
#import <Security/Security.h>
#include <node_api.h>

// Native Assessment Lifecycle States
typedef NS_ENUM(NSInteger, AEBridgeState) {
    AEBridgeStateIdle = 0,
    AEBridgeStateStarting = 1,
    AEBridgeStateActive = 2,
    AEBridgeStateFailed = 3,
    AEBridgeStateInterrupted = 4,
    AEBridgeStateEnding = 5,
    AEBridgeStateEnded = 6
};

#ifdef AAC_ENABLE_TEST_SIMULATION
#define AssessmentSessionDelegateWrapper AssessmentSessionDelegateWrapperTest
#endif

@interface AssessmentSessionDelegateWrapper : NSObject <AEAssessmentSessionDelegate>

@property (nonatomic, assign) AEBridgeState currentState;
@property (nonatomic, copy, nullable) NSString *lastErrorMessage;
@property (nonatomic, assign) NSInteger lastErrorCode;
@property (nonatomic, copy, nullable) NSString *lastErrorDomain;

- (nonnull instancetype)initWithThreadSafeFunction:(nonnull napi_threadsafe_function)tsfn;
- (void)cleanup;
- (void)dispatchNativeEvent:(nonnull NSString *)eventType
                    payload:(nonnull NSDictionary<NSString *, id> *)payload;

@end

#endif // ASSESSMENT_BRIDGE_H
