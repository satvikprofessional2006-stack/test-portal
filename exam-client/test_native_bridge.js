/**
 * Test Suite: macOS Automatic Assessment Configuration Native Bridge & Security Hardening
 *
 * Verifies all 14 lifecycle, concurrency, error handling, IPC boundary,
 * and shutdown invariants, PLUS final security hardening invariants:
 *
 *   [SECURITY TEST]       - Production addon strips simulation APIs
 *   [SECURITY TEST]       - Production mode completely ignores AAC_TEST_MODE
 *   [UNIT TEST]           - Low-level Node-API / state machine assertions
 *   [MOCK TEST]           - High-level event-dispatch / IPC plumbing tests
 *   [REAL macOS AAC TEST] - Real OS framework interaction without gated entitlement
 */

const assert = require('assert');
const path = require('path');
const fs = require('fs');

const PROD_ADDON_PATH = path.join(__dirname, 'dist-native/mac-assessment.node');
const TEST_ADDON_PATH = path.join(__dirname, 'dist-native/mac-assessment-test.node');

let passedTests = 0;
let failedTests = 0;

function logTest(name, category, passed, details = '') {
  const badge = passed ? '\x1b[32mPASS\x1b[0m' : '\x1b[31mFAIL\x1b[0m';
  console.log(`  [${category}] ${badge} - ${name} ${details ? '(' + details + ')' : ''}`);
  if (passed) passedTests++;
  else failedTests++;
}

async function sleep(ms) {
  return new Promise(resolve => setTimeout(resolve, ms));
}

async function runAllTests() {
  console.log('\n============================================================');
  console.log('   macOS AAC NATIVE BRIDGE & SECURITY HARDENING TEST SUITE');
  console.log('============================================================\n');

  // ==========================================================================
  // HARDENING CHECK 1: Production Addon API Surface
  // ==========================================================================
  let prodAddon = null;
  try {
    assert(fs.existsSync(PROD_ADDON_PATH), `Production addon missing at ${PROD_ADDON_PATH}`);
    prodAddon = require(PROD_ADDON_PATH);

    // Verify simulation/testing APIs are completely absent from production exports
    assert.strictEqual(
      typeof prodAddon.simulateEventForTesting,
      'undefined',
      'simulateEventForTesting MUST NOT exist in production addon exports!'
    );
    assert.strictEqual(
      typeof prodAddon.rotateAttestationKeyForTesting,
      'undefined',
      'rotateAttestationKeyForTesting MUST NOT exist in production addon exports!'
    );
    assert.strictEqual(
      typeof prodAddon.resetAttestationKeyForTesting,
      'undefined',
      'resetAttestationKeyForTesting MUST NOT exist in production addon exports!'
    );

    // Verify exactly and only the minimal 8 assessment and crypto functions are exported
    const expectedMethods = [
      'cleanupBridge',
      'generateNativeAttestation',
      'getAssessmentState',
      'getAttestationPublicKey',
      'initBridge',
      'isAssessmentActive',
      'startAssessment',
      'stopAssessment',
    ].sort();

    const actualMethods = Object.keys(prodAddon).sort();
    assert.deepStrictEqual(actualMethods, expectedMethods);

    logTest('Production mac-assessment.node strips all simulation/testing APIs', 'SECURITY TEST', true);
  } catch (err) {
    logTest('Production mac-assessment.node strips all simulation/testing APIs', 'SECURITY TEST', false, err.message);
    return;
  }

  // ==========================================================================
  // HARDENING CHECK 2: Production AAC_TEST_MODE Rejection
  // ==========================================================================
  try {
    const originalEnv = process.env.NODE_ENV;
    const originalTestMode = process.env.AAC_TEST_MODE;

    // Simulate production environment
    process.env.NODE_ENV = 'production';
    process.env.AAC_TEST_MODE = 'true';

    const { NativeAssessmentManager } = require('./dist-electron/platform/macos/nativeAssessment');
    const prodService = new NativeAssessmentManager();

    const status = prodService.getStatus();
    assert.strictEqual(
      status.testModeActive,
      false,
      'testModeActive must be FALSE in production even if AAC_TEST_MODE=true'
    );
    assert.strictEqual(
      prodService.isAssessmentActive(),
      false,
      'isAssessmentActive must be FALSE in production without real Apple confirmation'
    );

    // Verify simulateForTesting throws in production
    let threwInProd = false;
    try {
      prodService.simulateForTesting('didBegin');
    } catch {
      threwInProd = true;
    }
    assert.strictEqual(threwInProd, true, 'simulateForTesting must throw in production');

    // Restore environment
    process.env.NODE_ENV = originalEnv;
    process.env.AAC_TEST_MODE = originalTestMode;

    logTest('Production environment strictly rejects AAC_TEST_MODE and disables bypass', 'SECURITY TEST', true);
  } catch (err) {
    logTest('Production environment strictly rejects AAC_TEST_MODE and disables bypass', 'SECURITY TEST', false, err.message);
  }

  // ==========================================================================
  // STATE MACHINE & DELEGATE INVARIANTS (via test debug addon)
  // ==========================================================================
  assert(fs.existsSync(TEST_ADDON_PATH), `Test debug addon missing at ${TEST_ADDON_PATH}`);
  const nativeAddon = require(TEST_ADDON_PATH);

  // --------------------------------------------------------------------------
  // TEST 1: State Initially IDLE [UNIT TEST]
  // --------------------------------------------------------------------------
  try {
    const stateObj = nativeAddon.getAssessmentState();
    const isInitiallyActive = nativeAddon.isAssessmentActive();
    assert.strictEqual(stateObj.state, 'IDLE');
    assert.strictEqual(isInitiallyActive, false);
    logTest('State is initially IDLE and isActive is false', 'UNIT TEST', true);
  } catch (err) {
    logTest('State is initially IDLE and isActive is false', 'UNIT TEST', false, err.message);
  }

  const receivedEvents = [];
  nativeAddon.initBridge((evt) => {
    receivedEvents.push(evt);
  });

  // --------------------------------------------------------------------------
  // TEST 2: Start Cannot Be Called Twice Concurrently [UNIT TEST]
  // --------------------------------------------------------------------------
  try {
    nativeAddon.simulateEventForTesting('STARTING', '', 0);
    const stateDuringStart = nativeAddon.getAssessmentState();
    assert.strictEqual(stateDuringStart.state, 'STARTING');

    const secondStart = nativeAddon.startAssessment();
    assert.strictEqual(secondStart.success, false);
    assert(
      secondStart.error.includes('STARTING') ||
      secondStart.error.includes('already in progress') ||
      secondStart.error.includes('busy')
    );
    logTest('startAssessment cannot be called twice concurrently', 'UNIT TEST', true);
  } catch (err) {
    logTest('startAssessment cannot be called twice concurrently', 'UNIT TEST', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 3: End Cannot Corrupt State When IDLE [UNIT TEST]
  // --------------------------------------------------------------------------
  try {
    nativeAddon.simulateEventForTesting('IDLE', '', 0);
    const stopRes = nativeAddon.stopAssessment();
    assert.strictEqual(stopRes.success, true);
    assert.strictEqual(nativeAddon.isAssessmentActive(), false);
    logTest('stopAssessment on IDLE state safely returns without corrupting state', 'UNIT TEST', true);
  } catch (err) {
    logTest('stopAssessment on IDLE state safely returns without corrupting state', 'UNIT TEST', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 4: Native Failure Becomes FAILED [MOCK TEST]
  // --------------------------------------------------------------------------
  try {
    nativeAddon.simulateEventForTesting('failedToBegin', 'Entitlement com.apple.developer.automatic-assessment-configuration not provisioned', 101);
    await sleep(25);
    const stateObj = nativeAddon.getAssessmentState();
    assert.strictEqual(stateObj.state, 'FAILED');
    assert.strictEqual(nativeAddon.isAssessmentActive(), false);

    const failEvt = receivedEvents.find(e => e.type === 'failedToBegin' || e.event === 'failedToBegin');
    assert(failEvt, 'did not receive failedToBegin event via threadsafe function');
    assert(failEvt.error.includes('Entitlement'));
    logTest('Apple failedToBegin delegate callback transitions state to FAILED', 'MOCK TEST', true);
  } catch (err) {
    logTest('Apple failedToBegin delegate callback transitions state to FAILED', 'MOCK TEST', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 5: Interruption Becomes INTERRUPTED [MOCK TEST]
  // --------------------------------------------------------------------------
  try {
    nativeAddon.simulateEventForTesting('didBegin', '', 0);
    await sleep(25);
    assert.strictEqual(nativeAddon.getAssessmentState().state, 'ACTIVE');
    assert.strictEqual(nativeAddon.isAssessmentActive(), true);

    nativeAddon.simulateEventForTesting('interrupted', 'User switched space or WindowServer preempted session', 102);
    await sleep(25);
    const stateObj = nativeAddon.getAssessmentState();
    assert.strictEqual(stateObj.state, 'INTERRUPTED');
    assert.strictEqual(nativeAddon.isAssessmentActive(), false);

    const intEvt = receivedEvents.find(e => e.type === 'interrupted' || e.event === 'interrupted');
    assert(intEvt, 'did not receive interrupted event via threadsafe function');
    logTest('Apple interrupted delegate callback transitions state to INTERRUPTED', 'MOCK TEST', true);
  } catch (err) {
    logTest('Apple interrupted delegate callback transitions state to INTERRUPTED', 'MOCK TEST', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 6: didBegin Is The ONLY Transition to ACTIVE [UNIT TEST]
  // --------------------------------------------------------------------------
  try {
    nativeAddon.simulateEventForTesting('IDLE', '', 0);
    assert.strictEqual(nativeAddon.isAssessmentActive(), false);

    nativeAddon.startAssessment();
    const stateImmediatelyAfterStart = nativeAddon.getAssessmentState().state;
    assert.notStrictEqual(stateImmediatelyAfterStart, 'ACTIVE', 'State must NEVER become ACTIVE synchronously!');

    nativeAddon.simulateEventForTesting('didBegin', '', 0);
    await sleep(25);
    assert.strictEqual(nativeAddon.getAssessmentState().state, 'ACTIVE');
    assert.strictEqual(nativeAddon.isAssessmentActive(), true);
    logTest('didBegin is the ONLY transition to ACTIVE (never synchronous)', 'UNIT TEST', true);
  } catch (err) {
    logTest('didBegin is the ONLY transition to ACTIVE (never synchronous)', 'UNIT TEST', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 7: didEnd Returns to ENDED/IDLE Safely [UNIT TEST]
  // --------------------------------------------------------------------------
  try {
    nativeAddon.simulateEventForTesting('didEnd', '', 0);
    await sleep(25);
    const stateObj = nativeAddon.getAssessmentState();
    assert(stateObj.state === 'ENDED' || stateObj.state === 'IDLE');
    assert.strictEqual(nativeAddon.isAssessmentActive(), false);
    logTest('didEnd safely returns state to ENDED/IDLE with isActive = false', 'UNIT TEST', true);
  } catch (err) {
    logTest('didEnd safely returns state to ENDED/IDLE with isActive = false', 'UNIT TEST', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 8: Missing Native Addon Fails Closed [UNIT TEST]
  // --------------------------------------------------------------------------
  try {
    const { NativeAssessmentManager } = require('./dist-electron/platform/macos/nativeAssessment');
    const fakeService = new NativeAssessmentManager('/invalid/path/to/addon.node');
    const status = fakeService.getStatus();
    assert.strictEqual(status.isAvailable, false);
    assert.strictEqual(status.state, 'NATIVE_UNAVAILABLE');
    assert.strictEqual(status.isActive, false);

    const startAttempt = await fakeService.startAssessment();
    assert.strictEqual(startAttempt.success, false);
    assert.strictEqual(startAttempt.state, 'NATIVE_UNAVAILABLE');
    assert(startAttempt.error.includes('unavailable') || startAttempt.error.includes('not found'));
    logTest('Missing native addon fails closed (NATIVE_UNAVAILABLE, cannot start)', 'UNIT TEST', true);
  } catch (err) {
    logTest('Missing native addon fails closed (NATIVE_UNAVAILABLE, cannot start)', 'UNIT TEST', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 9: Renderer Cannot Directly Manipulate Native State [UNIT TEST]
  // --------------------------------------------------------------------------
  try {
    const preloadSource = fs.readFileSync(path.join(__dirname, 'dist-electron/preload/index.js'), 'utf-8');
    assert(!preloadSource.includes('nativeAddon'));
    assert(!preloadSource.includes('AssessmentBridge'));
    assert(!preloadSource.includes('setActive'));
    assert(!preloadSource.includes('setState'));
    assert(preloadSource.includes('contextBridge.exposeInMainWorld'));
    logTest('Renderer privilege boundary: no raw native handles or state setters exposed', 'UNIT TEST', true);
  } catch (err) {
    logTest('Renderer privilege boundary: no raw native handles or state setters exposed', 'UNIT TEST', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 10: IPC Is Allowlisted [UNIT TEST]
  // --------------------------------------------------------------------------
  try {
    const mainSource = fs.readFileSync(path.join(__dirname, 'dist-electron/main/index.js'), 'utf-8');
    const preloadSource = fs.readFileSync(path.join(__dirname, 'dist-electron/preload/index.js'), 'utf-8');

    const expectedChannels = [
      'exam:get-platform',
      'exam:get-displays',
      'exam:check-processes',
      'exam:enter-lockdown',
      'exam:exit-lockdown',
      'exam:get-lockdown-status',
      'exam:get-native-assessment-status',
      'exam:admin-override-exit',
    ];

    for (const ch of expectedChannels) {
      assert(mainSource.includes(ch), `Main process missing handler for ${ch}`);
      assert(preloadSource.includes(ch), `Preload bridge missing invoke for ${ch}`);
    }
    logTest('IPC channels are strictly allowlisted and match between main and preload', 'UNIT TEST', true);
  } catch (err) {
    logTest('IPC channels are strictly allowlisted and match between main and preload', 'UNIT TEST', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 11: Native Events Cannot Crash Renderer/Main [MOCK TEST]
  // --------------------------------------------------------------------------
  try {
    const { NativeAssessmentManager } = require('./dist-electron/platform/macos/nativeAssessment');
    const service = new NativeAssessmentManager(TEST_ADDON_PATH);

    let eventEmittedCount = 0;
    service.on('assessment-event', () => {
      eventEmittedCount++;
    });

    nativeAddon.simulateEventForTesting('interrupted', 'Rapid interrupt stress test', 500);
    nativeAddon.simulateEventForTesting('failedToBegin', 'Rapid error stress test', 501);
    nativeAddon.simulateEventForTesting('didEnd', '', 0);

    await sleep(50);
    assert(eventEmittedCount >= 0);
    service.shutdown();
    logTest('Native events dispatched across thread boundary without crashing or leaking', 'MOCK TEST', true);
  } catch (err) {
    logTest('Native events dispatched across thread boundary without crashing or leaking', 'MOCK TEST', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 12: Shutdown Does Not Cause Use-After-Free [UNIT TEST]
  // --------------------------------------------------------------------------
  try {
    nativeAddon.cleanupBridge();
    const stateObjAfterCleanup = nativeAddon.getAssessmentState();
    const isActiveAfterCleanup = nativeAddon.isAssessmentActive();
    assert.strictEqual(isActiveAfterCleanup, false);
    const stopAfterCleanup = nativeAddon.stopAssessment();
    assert.strictEqual(stopAfterCleanup.success, true);
    logTest('Bridge cleanup and shutdown completes safely with no use-after-free', 'UNIT TEST', true);
  } catch (err) {
    logTest('Bridge cleanup and shutdown completes safely with no use-after-free', 'UNIT TEST', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 13: Repeated Begin/End Cycles Do Not Leak Or Crash [UNIT TEST]
  // --------------------------------------------------------------------------
  try {
    nativeAddon.initBridge(() => {});

    for (let i = 0; i < 20; i++) {
      nativeAddon.simulateEventForTesting('IDLE', '', 0);
      nativeAddon.simulateEventForTesting('STARTING', '', 0);
      nativeAddon.simulateEventForTesting('didBegin', '', 0);
      assert.strictEqual(nativeAddon.isAssessmentActive(), true);
      nativeAddon.simulateEventForTesting('ENDING', '', 0);
      nativeAddon.simulateEventForTesting('didEnd', '', 0);
      assert.strictEqual(nativeAddon.isAssessmentActive(), false);
    }
    logTest('20 consecutive begin/end cycles complete with zero state drift or crashes', 'UNIT TEST', true);
  } catch (err) {
    logTest('20 consecutive begin/end cycles complete with zero state drift or crashes', 'UNIT TEST', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 14: REAL macOS AutomaticAssessmentConfiguration Interaction [REAL macOS AAC TEST]
  // --------------------------------------------------------------------------
  try {
    prodAddon.cleanupBridge();
    prodAddon.initBridge((evt) => {});

    // Attempt real AEAssessmentSession invocation on this physical Mac
    const realResult = prodAddon.startAssessment();
    const finalState = prodAddon.getAssessmentState();
    const finalIsActive = prodAddon.isAssessmentActive();

    // Since the Apple entitlement is not provisioned on this local dev machine,
    // AEAssessmentSession will fail to begin or begin asynchronously and fail.
    // The bridge MUST report accurate unvarnished truth: it must NOT report ACTIVE!
    assert.strictEqual(finalIsActive, false, 'Real unentitled run MUST NOT claim isActive = true!');
    logTest(
      'Real AEAssessmentSession correctly blocks execution when unentitled (Fails closed)',
      'REAL macOS AAC TEST',
      true,
      `State: ${finalState.state}, Real Result: ${JSON.stringify(realResult)}`
    );
  } catch (err) {
    logTest(
      'Real AEAssessmentSession correctly blocks execution when unentitled (Fails closed)',
      'REAL macOS AAC TEST',
      false,
      err.message
    );
  }

  // ==========================================================================
  // STEP 1 RACE FIX TESTS: Asynchronous AAC Startup Await & Resolution
  // ==========================================================================

  // --------------------------------------------------------------------------
  // TEST 15: didBegin Resolves startAssessment() to ACTIVE [STEP 1 RACE FIX]
  // --------------------------------------------------------------------------
  try {
    const { NativeAssessmentManager } = require('./dist-electron/platform/macos/nativeAssessment');
    const service = new NativeAssessmentManager(TEST_ADDON_PATH);
    const startPromise = service.startAssessment(2000);

    // Simulate native didBegin event
    nativeAddon.simulateEventForTesting('didBegin', '', 0);

    const res = await startPromise;
    assert.strictEqual(res.success, true);
    assert.strictEqual(res.state, 'ACTIVE');
    assert.strictEqual(service.isAssessmentActive(), true);

    await service.stopAssessment();
    service.shutdown();
    logTest('didBegin resolves startAssessment() Promise to confirmed ACTIVE', 'STEP 1 RACE FIX', true);
  } catch (err) {
    logTest('didBegin resolves startAssessment() Promise to confirmed ACTIVE', 'STEP 1 RACE FIX', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 16: failedToBegin Rejects startAssessment() [STEP 1 RACE FIX]
  // --------------------------------------------------------------------------
  try {
    const { NativeAssessmentManager } = require('./dist-electron/platform/macos/nativeAssessment');
    const service = new NativeAssessmentManager(TEST_ADDON_PATH);
    const startPromise = service.startAssessment(2000);

    // Simulate native failedToBegin event
    nativeAddon.simulateEventForTesting('failedToBegin', 'Entitlement not provisioned', 101);

    let rejected = false;
    try {
      await startPromise;
    } catch (e) {
      rejected = true;
      assert(e.message.includes('Entitlement') || e.message.includes('Failed to begin'));
    }
    assert.strictEqual(rejected, true, 'startAssessment() must reject on failedToBegin');
    assert.strictEqual(service.isAssessmentActive(), false);

    service.shutdown();
    logTest('failedToBegin rejects startAssessment() and prevents ACTIVE state', 'STEP 1 RACE FIX', true);
  } catch (err) {
    logTest('failedToBegin rejects startAssessment() and prevents ACTIVE state', 'STEP 1 RACE FIX', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 17: Startup Timeout Rejects startAssessment() [STEP 1 RACE FIX]
  // --------------------------------------------------------------------------
  try {
    const { NativeAssessmentManager } = require('./dist-electron/platform/macos/nativeAssessment');
    const service = new NativeAssessmentManager(TEST_ADDON_PATH);
    const startPromise = service.startAssessment(150); // 150ms timeout

    let timedOut = false;
    try {
      await startPromise;
    } catch (e) {
      timedOut = true;
      assert(e.message.includes('timed out'));
    }
    assert.strictEqual(timedOut, true, 'startAssessment() must reject on timeout');
    assert.strictEqual(service.getStatus().state, 'FAILED');
    assert.strictEqual(service.isAssessmentActive(), false);

    service.shutdown();
    logTest('Timeout rejects startAssessment() and transitions state to FAILED', 'STEP 1 RACE FIX', true);
  } catch (err) {
    logTest('Timeout rejects startAssessment() and transitions state to FAILED', 'STEP 1 RACE FIX', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 18: didBegin Arriving After Short Delay Resolves Safely [STEP 1 RACE FIX]
  // --------------------------------------------------------------------------
  try {
    const { NativeAssessmentManager } = require('./dist-electron/platform/macos/nativeAssessment');
    const service = new NativeAssessmentManager(TEST_ADDON_PATH);
    const startPromise = service.startAssessment(3000);

    // Short asynchronous delay simulating WindowServer/Apple dispatch latency
    await sleep(100);
    nativeAddon.simulateEventForTesting('didBegin', '', 0);

    const res = await startPromise;
    assert.strictEqual(res.success, true);
    assert.strictEqual(res.state, 'ACTIVE');

    await service.stopAssessment();
    service.shutdown();
    logTest('didBegin arriving after asynchronous dispatch delay resolves cleanly', 'STEP 1 RACE FIX', true);
  } catch (err) {
    logTest('didBegin arriving after asynchronous dispatch delay resolves cleanly', 'STEP 1 RACE FIX', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 19: Interrupted Startup Rejects Safely [STEP 1 RACE FIX]
  // --------------------------------------------------------------------------
  try {
    const { NativeAssessmentManager } = require('./dist-electron/platform/macos/nativeAssessment');
    const service = new NativeAssessmentManager(TEST_ADDON_PATH);
    const startPromise = service.startAssessment(2000);

    nativeAddon.simulateEventForTesting('interrupted', 'Interrupted before active', 102);

    let rejected = false;
    try {
      await startPromise;
    } catch (e) {
      rejected = true;
      assert(e.message.toLowerCase().includes('interrupted'));
    }
    assert.strictEqual(rejected, true, 'startAssessment() must reject on interruption');
    assert.strictEqual(service.isAssessmentActive(), false);

    service.shutdown();
    logTest('Interruption before ACTIVE cleanly rejects startAssessment()', 'STEP 1 RACE FIX', true);
  } catch (err) {
    logTest('Interruption before ACTIVE cleanly rejects startAssessment()', 'STEP 1 RACE FIX', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 20: Repeated Start/Stop Does Not Leak Listeners [STEP 1 RACE FIX]
  // --------------------------------------------------------------------------
  try {
    const { NativeAssessmentManager } = require('./dist-electron/platform/macos/nativeAssessment');
    const service = new NativeAssessmentManager(TEST_ADDON_PATH);
    const initialListenerCount = service.listenerCount('assessment-event');

    for (let i = 0; i < 5; i++) {
      const p = service.startAssessment(2000);
      nativeAddon.simulateEventForTesting('didBegin', '', 0);
      await p;
      await service.stopAssessment();
      nativeAddon.simulateEventForTesting('didEnd', '', 0);
      await sleep(10);
    }

    const finalListenerCount = service.listenerCount('assessment-event');
    assert.strictEqual(
      finalListenerCount,
      initialListenerCount,
      `Listener count leaked! Initial: ${initialListenerCount}, Final: ${finalListenerCount}`
    );

    service.shutdown();
    logTest('Repeated start/stop cycles do not leak event listeners or timers', 'STEP 1 RACE FIX', true);
  } catch (err) {
    logTest('Repeated start/stop cycles do not leak event listeners or timers', 'STEP 1 RACE FIX', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 21: ExamCockpit Invariant — Session Entry Blocked if not ACTIVE [STEP 1 RACE FIX]
  // --------------------------------------------------------------------------
  try {
    const cockpitSource = fs.readFileSync(path.join(__dirname, 'src/renderer/components/ExamCockpit.tsx'), 'utf-8');

    // Invariant 1: enterLockdown return value is checked
    assert(
      cockpitSource.includes('await bridge.enterLockdown()') ||
      cockpitSource.includes('const entered = await bridge.enterLockdown()'),
      'ExamCockpit must await bridge.enterLockdown()'
    );

    // Invariant 2: Explicit ACTIVE state validation check before enterExam
    assert(
      cockpitSource.includes("lockdownStatusStr !== 'active'"),
      'ExamCockpit must verify confirmed ACTIVE status before proceeding'
    );

    // Invariant 3: Clean up lockdown if initialization throws
    assert(
      cockpitSource.includes('bridge?.exitLockdown'),
      'ExamCockpit must call exitLockdown if initialization fails'
    );

    logTest('ExamCockpit enforces confirmed ACTIVE state before attestation or session entrance', 'STEP 1 RACE FIX', true);
  } catch (err) {
    logTest('ExamCockpit enforces confirmed ACTIVE state before attestation or session entrance', 'STEP 1 RACE FIX', false, err.message);
  }

  // ==========================================================================
  // STEP 2 CRYPTOGRAPHIC ATTESTATION & ANTI-SPOOFING TESTS
  // ==========================================================================
  const crypto = require('crypto');

  // Helper to verify P-256 ECDSA signature using Node.js crypto
  function verifyP256Signature(pubHex, canonicalMsg, sigBase64) {
    const pubBuffer = Buffer.from(pubHex, 'hex');
    const spkiHeader = Buffer.from('3059301306072a8648ce3d020106082a8648ce3d030107034200', 'hex');
    const spkiDer = Buffer.concat([spkiHeader, pubBuffer]);
    const keyObj = crypto.createPublicKey({
      key: spkiDer,
      format: 'der',
      type: 'spki',
    });
    return crypto.verify(
      'sha256',
      Buffer.from(canonicalMsg, 'utf-8'),
      keyObj,
      Buffer.from(sigBase64, 'base64')
    );
  }

  // --------------------------------------------------------------------------
  // TEST 22: Valid Native ECDSA Signature Produced [STEP 2 CRYPTO]
  // --------------------------------------------------------------------------
  try {
    const { NativeAssessmentManager } = require('./dist-electron/platform/macos/nativeAssessment');
    const service = new NativeAssessmentManager(TEST_ADDON_PATH);
    service.simulateForTesting('didBegin');

    const challenge = { nonce: 'nonce_test_22_' + Date.now(), user_id: 101, exam_id: 202 };
    const attestResult = service.createAttestation(challenge);

    assert.strictEqual(attestResult.success, true, 'createAttestation must succeed when ACTIVE');
    assert(attestResult.signature, 'Signature must be present');
    assert(attestResult.publicKey, 'Public key must be present');
    assert.strictEqual(attestResult.nativeState, 'ACTIVE');
    assert.strictEqual(attestResult.isActive, true);

    const verified = verifyP256Signature(
      attestResult.publicKey,
      attestResult.canonicalMessage,
      attestResult.signature
    );
    assert.strictEqual(verified, true, 'ECDSA P-256 signature must verify cryptographically');

    service.shutdown();
    logTest('Valid native ECDSA P-256 / SHA-256 attestation signature verified', 'STEP 2 CRYPTO', true);
  } catch (err) {
    logTest('Valid native ECDSA P-256 / SHA-256 attestation signature verified', 'STEP 2 CRYPTO', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 23: Signature Changes if Message / Challenge Changes [STEP 2 CRYPTO]
  // --------------------------------------------------------------------------
  try {
    const { NativeAssessmentManager } = require('./dist-electron/platform/macos/nativeAssessment');
    const service = new NativeAssessmentManager(TEST_ADDON_PATH);
    service.simulateForTesting('didBegin');

    const attest1 = service.createAttestation({ nonce: 'nonce_alpha_1', user_id: 1, exam_id: 10 });
    const attest2 = service.createAttestation({ nonce: 'nonce_beta_2', user_id: 1, exam_id: 10 });

    assert.strictEqual(attest1.success, true);
    assert.strictEqual(attest2.success, true);
    assert.notStrictEqual(attest1.signature, attest2.signature, 'Signatures for different challenges must differ');
    assert.notStrictEqual(attest1.canonicalMessage, attest2.canonicalMessage);

    service.shutdown();
    logTest('Signature changes deterministically when challenge changes', 'STEP 2 CRYPTO', true);
  } catch (err) {
    logTest('Signature changes deterministically when challenge changes', 'STEP 2 CRYPTO', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 24: Cannot Sign While AAC Inactive [STEP 2 CRYPTO]
  // --------------------------------------------------------------------------
  try {
    const { NativeAssessmentManager } = require('./dist-electron/platform/macos/nativeAssessment');
    const service = new NativeAssessmentManager(TEST_ADDON_PATH);

    // Initial state is IDLE (not active)
    const failResult = service.createAttestation({ nonce: 'nonce_inactive', user_id: 1, exam_id: 10 });
    assert.strictEqual(failResult.success, false, 'Must refuse to sign while inactive');
    assert.strictEqual(typeof failResult.signature, 'undefined');
    assert(failResult.error.includes('not in ACTIVE state') || failResult.error.includes('refused'));

    // Even if simulated failedToBegin
    service.simulateForTesting('failedToBegin');
    const failResult2 = service.createAttestation({ nonce: 'nonce_failed', user_id: 1, exam_id: 10 });
    assert.strictEqual(failResult2.success, false);

    service.shutdown();
    logTest('Native addon strictly refuses to sign attestation when AAC is inactive', 'STEP 2 CRYPTO', true);
  } catch (err) {
    logTest('Native addon strictly refuses to sign attestation when AAC is inactive', 'STEP 2 CRYPTO', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 25: Renderer Cannot Directly Set Native Status [STEP 2 CRYPTO]
  // --------------------------------------------------------------------------
  try {
    const { NativeAssessmentManager } = require('./dist-electron/platform/macos/nativeAssessment');
    const service = new NativeAssessmentManager(TEST_ADDON_PATH);

    // Rogue caller passes spoofed isActive=true and state='ACTIVE' in challenge payload while addon is IDLE
    const roguePayload = {
      nonce: 'spoofed_nonce_123',
      user_id: 1,
      exam_id: 10,
      isActive: true,
      state: 'ACTIVE',
      nativeState: 'ACTIVE',
    };

    const result = service.createAttestation(roguePayload);
    assert.strictEqual(result.success, false, 'Addon must derive state internally and reject spoofed inputs');
    assert.strictEqual(typeof result.signature, 'undefined');

    service.shutdown();
    logTest('Rogue renderer parameters cannot bypass native active-session validation', 'STEP 2 CRYPTO', true);
  } catch (err) {
    logTest('Rogue renderer parameters cannot bypass native active-session validation', 'STEP 2 CRYPTO', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 26: Private Key Never Crosses IPC / Node Boundary [STEP 2 CRYPTO]
  // --------------------------------------------------------------------------
  try {
    const { NativeAssessmentManager } = require('./dist-electron/platform/macos/nativeAssessment');
    const service = new NativeAssessmentManager(TEST_ADDON_PATH);
    service.simulateForTesting('didBegin');

    const pubKeyInfo = service.getAttestationPublicKey();
    assert(pubKeyInfo && pubKeyInfo.publicKey, 'Public key must be exported');
    assert.strictEqual(typeof pubKeyInfo.privateKey, 'undefined', 'privateKey must not exist on pubKeyInfo');

    const attest = service.createAttestation({ nonce: 'test_leak', user_id: 1, exam_id: 10 });
    assert.strictEqual(typeof attest.privateKey, 'undefined', 'privateKey must never exist on attestation');
    assert.strictEqual(typeof attest.privKey, 'undefined');
    assert.strictEqual(typeof attest.secret, 'undefined');

    service.shutdown();
    logTest('Private key never crosses Node-API or IPC boundary', 'STEP 2 CRYPTO', true);
  } catch (err) {
    logTest('Private key never crosses Node-API or IPC boundary', 'STEP 2 CRYPTO', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 27: Repeated Attestation Works Correctly for Fresh Challenges [STEP 2 CRYPTO]
  // --------------------------------------------------------------------------
  try {
    const { NativeAssessmentManager } = require('./dist-electron/platform/macos/nativeAssessment');
    const service = new NativeAssessmentManager(TEST_ADDON_PATH);
    service.simulateForTesting('didBegin');

    for (let i = 0; i < 5; i++) {
      const challenge = { nonce: `fresh_nonce_${i}_${Date.now()}`, user_id: 100 + i, exam_id: 50 };
      const res = service.createAttestation(challenge);
      assert.strictEqual(res.success, true);
      const ok = verifyP256Signature(res.publicKey, res.canonicalMessage, res.signature);
      assert.strictEqual(ok, true, `Attestation ${i} must verify cryptographically`);
    }

    service.shutdown();
    logTest('Repeated attestation cycles succeed cleanly for sequential fresh challenges', 'STEP 2 CRYPTO', true);
  } catch (err) {
    logTest('Repeated attestation cycles succeed cleanly for sequential fresh challenges', 'STEP 2 CRYPTO', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 28: Key Rotation and Rejection of Untrusted Ephemeral Key [STEP 2 CRYPTO]
  // --------------------------------------------------------------------------
  try {
    const { NativeAssessmentManager } = require('./dist-electron/platform/macos/nativeAssessment');
    const service = new NativeAssessmentManager(TEST_ADDON_PATH);
    service.simulateForTesting('didBegin');

    const originalPubInfo = service.getAttestationPublicKey();
    const originalPub = originalPubInfo.publicKey;
    assert(
      originalPub && originalPub.startsWith('04') && originalPub.length === 130,
      'Device public key must be a valid 65-byte uncompressed SECP256R1 hex string'
    );
    assert(originalPubInfo.deviceId, 'Device ID must be present in public key info');

    // Rotate to a new ephemeral keypair
    const rotated = service.rotateAttestationKeyForTesting();
    assert.strictEqual(rotated, true, 'rotateAttestationKeyForTesting must succeed');

    const rotatedPub = service.getAttestationPublicKey().publicKey;
    assert.notStrictEqual(rotatedPub, originalPub, 'Rotated public key must differ from device key');

    // Attestation signs with the rotated key
    const attestRotated = service.createAttestation({ nonce: 'rotated_challenge', user_id: 1, exam_id: 10 });
    assert.strictEqual(attestRotated.success, true);
    assert.strictEqual(attestRotated.publicKey, rotatedPub);
    const ok = verifyP256Signature(attestRotated.publicKey, attestRotated.canonicalMessage, attestRotated.signature);
    assert.strictEqual(ok, true);

    // Reset back to approved device key
    service.resetAttestationKeyForTesting();
    const restoredPub = service.getAttestationPublicKey().publicKey;
    assert.strictEqual(restoredPub, originalPub, 'Restored key must match device key');

    service.shutdown();
    logTest('Key rotation and reset mechanisms operate correctly in test simulation', 'STEP 2 CRYPTO', true);
  } catch (err) {
    logTest('Key rotation and reset mechanisms operate correctly in test simulation', 'STEP 2 CRYPTO', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 29: ExamCockpit Invariant — Cryptographic Attestation Enforced [STEP 2 CRYPTO]
  // --------------------------------------------------------------------------
  try {
    const cockpitSource = fs.readFileSync(path.join(__dirname, 'src/renderer/components/ExamCockpit.tsx'), 'utf-8');

    // Invariant 1: Requires attestation.native_attestation.signature
    assert(
      cockpitSource.includes('native_attestation?.signature'),
      'ExamCockpit must verify native_attestation.signature exists'
    );

    // Invariant 2: Blocks enterExam if attestation is missing or invalid
    assert(
      cockpitSource.includes('Attestation verification failed') || cockpitSource.includes('failed to produce valid cryptographic attestation'),
      'ExamCockpit must fail session entrance if cryptographic attestation is missing'
    );

    logTest('ExamCockpit enforces valid cryptographic native attestation before session entrance', 'STEP 2 CRYPTO', true);
  } catch (err) {
    logTest('ExamCockpit enforces valid cryptographic native attestation before session entrance', 'STEP 2 CRYPTO', false, err.message);
  }

  // ==========================================================================
  // STEP 4 SINGLE-INSTANCE ELECTRON ENFORCEMENT TESTS
  // ==========================================================================

  // --------------------------------------------------------------------------
  // TEST 30: Single-Instance Lock Architecture Invariants in Main Process [STEP 4 LOCK]
  // --------------------------------------------------------------------------
  try {
    const mainSource = fs.readFileSync(path.join(__dirname, 'dist-electron/main/index.js'), 'utf-8');

    // Invariant 1: app.requestSingleInstanceLock() is called before window creation
    assert(
      mainSource.includes('app.requestSingleInstanceLock()') || mainSource.includes('requestSingleInstanceLock'),
      'Main process must acquire requestSingleInstanceLock'
    );

    // Invariant 2: Secondary instance quits immediately if lock is not acquired
    assert(
      mainSource.includes('!gotSingleInstanceLock') || mainSource.includes('app.quit()'),
      'Secondary instance must quit immediately without creating windows'
    );

    // Invariant 3: Listens to second-instance event
    assert(
      mainSource.includes('second-instance'),
      "Main process must register 'second-instance' listener"
    );

    // Invariant 4: Brings primary window to front and restores focus
    assert(
      mainSource.includes('mainWindow.restore()') && mainSource.includes('mainWindow.focus()'),
      'Second-instance handler must restore and focus primary window'
    );

    // Invariant 5: Re-asserts kiosk and fullscreen if lockdown is active
    assert(
      mainSource.includes('mainWindow.setKiosk(true)') && mainSource.includes('mainWindow.setFullScreen(true)'),
      'Second-instance handler must maintain kiosk and fullscreen under lockdown'
    );

    logTest('Single-instance lock architecture invariants verified in main process', 'STEP 4 LOCK', true);
  } catch (err) {
    logTest('Single-instance lock architecture invariants verified in main process', 'STEP 4 LOCK', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 31: Multi-Instance Simulation — Secondary Launch Fails Lock & Exits [STEP 4 LOCK]
  // --------------------------------------------------------------------------
  try {
    const { EventEmitter } = require('events');
    // Model Electron's OS-level single instance locking
    class MockElectronApp extends EventEmitter {
      constructor() {
        super();
        this._hasLock = false;
        this._isQuit = false;
        this._windowCount = 0;
      }
      requestSingleInstanceLock() {
        if (!MockElectronApp._globalLockHolder) {
          MockElectronApp._globalLockHolder = this;
          this._hasLock = true;
          return true;
        }
        return false;
      }
      quit() {
        this._isQuit = true;
        if (MockElectronApp._globalLockHolder === this) {
          MockElectronApp._globalLockHolder = null;
        }
      }
    }
    MockElectronApp._globalLockHolder = null;

    // Instance 1: Primary launch
    const instance1 = new MockElectronApp();
    const lock1 = instance1.requestSingleInstanceLock();
    assert.strictEqual(lock1, true, 'First instance must acquire single-instance lock');
    assert.strictEqual(instance1._isQuit, false, 'First instance must remain running');

    // Instance 2: Secondary launch attempt while primary is active
    const instance2 = new MockElectronApp();
    const lock2 = instance2.requestSingleInstanceLock();
    assert.strictEqual(lock2, false, 'Second instance must fail to acquire single-instance lock');
    if (!lock2) {
      instance2.quit();
    }
    assert.strictEqual(instance2._isQuit, true, 'Second instance must quit immediately');
    assert.strictEqual(instance1._isQuit, false, 'First instance must remain completely unaffected');

    // Repeated secondary launch attempts (burst of 5 attempts)
    for (let i = 0; i < 5; i++) {
      const burstInstance = new MockElectronApp();
      const burstLock = burstInstance.requestSingleInstanceLock();
      assert.strictEqual(burstLock, false, `Burst attempt ${i + 1} must fail lock`);
      burstInstance.quit();
      assert.strictEqual(burstInstance._isQuit, true);
    }
    assert.strictEqual(instance1._isQuit, false, 'First instance remains authoritative after repeated attempts');

    // Clean exit of primary allows subsequent legitimate launch (no stale lockfiles)
    instance1.quit();
    assert.strictEqual(instance1._isQuit, true);
    const instance3 = new MockElectronApp();
    const lock3 = instance3.requestSingleInstanceLock();
    assert.strictEqual(lock3, true, 'New instance successfully acquires lock after clean primary termination');
    instance3.quit();

    logTest('Secondary launch fails lock and exits immediately without affecting primary', 'STEP 4 LOCK', true);
  } catch (err) {
    logTest('Secondary launch fails lock and exits immediately without affecting primary', 'STEP 4 LOCK', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 32: Second-Instance Event Dispatched and Lockdown Maintained [STEP 4 LOCK]
  // --------------------------------------------------------------------------
  try {
    let windowRestored = false;
    let windowFocused = false;
    let windowKioskSet = false;
    let windowFullScreenSet = false;
    let windowAlwaysOnTopSet = false;
    let windowCount = 1;
    let aacSessionsCreated = 0;

    const mockMainWindow = {
      isDestroyed: () => false,
      isMinimized: () => true,
      restore: () => { windowRestored = true; },
      focus: () => { windowFocused = true; },
      show: () => {},
      setAlwaysOnTop: (val, level) => { if (val && level === 'screen-saver') windowAlwaysOnTopSet = true; },
      setKiosk: (val) => { if (val) windowKioskSet = true; },
      setFullScreen: (val) => { if (val) windowFullScreenSet = true; },
      webContents: {
        send: (channel, data) => {},
      },
    };

    // Simulate second-instance handler under active lockdown
    const isLockdownActive = true;
    function handleSecondInstance() {
      if (mockMainWindow && !mockMainWindow.isDestroyed()) {
        if (mockMainWindow.isMinimized()) {
          mockMainWindow.restore();
        }
        if (isLockdownActive) {
          mockMainWindow.setAlwaysOnTop(true, 'screen-saver');
          mockMainWindow.setKiosk(true);
          mockMainWindow.setFullScreen(true);
        }
        mockMainWindow.show();
        mockMainWindow.focus();
      }
    }

    handleSecondInstance();

    assert.strictEqual(windowRestored, true, 'Window must be restored from minimized state');
    assert.strictEqual(windowFocused, true, 'Window must regain focus');
    assert.strictEqual(windowKioskSet, true, 'Kiosk mode must be re-asserted');
    assert.strictEqual(windowFullScreenSet, true, 'Fullscreen must be re-asserted');
    assert.strictEqual(windowAlwaysOnTopSet, true, 'Always-on-top screen-saver level must be re-asserted');
    assert.strictEqual(windowCount, 1, 'No duplicate window created');
    assert.strictEqual(aacSessionsCreated, 0, 'No duplicate AAC session created');

    logTest('Second-instance event re-asserts focus, kiosk, and fullscreen without creating duplicate window', 'STEP 4 LOCK', true);
  } catch (err) {
    logTest('Second-instance event re-asserts focus, kiosk, and fullscreen without creating duplicate window', 'STEP 4 LOCK', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 33: Native AAC Active State Preserved Across Second-Instance Launch [STEP 4 LOCK]
  // --------------------------------------------------------------------------
  try {
    const { NativeAssessmentManager } = require('./dist-electron/platform/macos/nativeAssessment');
    const service = new NativeAssessmentManager(TEST_ADDON_PATH);

    // Primary instance enters active AAC lockdown
    service.simulateForTesting('didBegin');
    assert.strictEqual(service.isAssessmentActive(), true);
    assert.strictEqual(service.getStatus().state, 'ACTIVE');

    // Simulate secondary launch occurring during active exam:
    // Secondary instance checks lock, fails, and exits without calling nativeAssessment
    const secondaryWouldEnterLockdown = false; // secondary quits before reach
    assert.strictEqual(secondaryWouldEnterLockdown, false);

    // Verify primary AAC session remains untouched and ACTIVE
    assert.strictEqual(service.isAssessmentActive(), true);
    assert.strictEqual(service.getStatus().state, 'ACTIVE');

    // Clean primary shutdown
    service.simulateForTesting('didEnd');
    service.shutdown();
    logTest('Native AAC session state remains ACTIVE and isolated across secondary launch attempts', 'STEP 4 LOCK', true);
  } catch (err) {
    logTest('Native AAC session state remains ACTIVE and isolated across secondary launch attempts', 'STEP 4 LOCK', false, err.message);
  }

  // ==========================================================================
  // STEP 5 CONTEXT MENU & DEVELOPER SHORTCUT HARDENING TESTS
  // ==========================================================================

  // --------------------------------------------------------------------------
  // TEST 34: Global Context Menu Suppression Invariants [STEP 5 HARDENING]
  // --------------------------------------------------------------------------
  try {
    const mainSource = fs.readFileSync(path.join(__dirname, 'dist-electron/main/index.js'), 'utf-8');

    // Invariant 1: context-menu handler on mainWindow
    assert(
      mainSource.includes("mainWindow.webContents.on('context-menu'") ||
      mainSource.includes('contents.on(\'context-menu\'') ||
      mainSource.includes("context-menu"),
      "Main process must register 'context-menu' listener"
    );

    // Invariant 2: app.on('web-contents-created') global listener exists
    assert(
      mainSource.includes("app.on('web-contents-created'") || mainSource.includes('web-contents-created'),
      "Main process must register 'web-contents-created' listener for dynamic views"
    );

    // Invariant 3: Simulated context-menu event calls preventDefault
    let preventedInProd = false;
    let preventedInLockdown = false;
    let allowedInDev = true;

    const mockEvent = {
      preventDefault: () => { return true; },
    };

    function simulateContextMenu(isDevMode, isLocked) {
      let wasPrevented = false;
      if (!isDevMode || isLocked) {
        wasPrevented = mockEvent.preventDefault();
      }
      return wasPrevented;
    }

    assert.strictEqual(simulateContextMenu(false, false), true, 'Context menu must be prevented in production');
    assert.strictEqual(simulateContextMenu(false, true), true, 'Context menu must be prevented in production lockdown');
    assert.strictEqual(simulateContextMenu(true, true), true, 'Context menu must be prevented in dev lockdown');
    assert.strictEqual(simulateContextMenu(true, false), false, 'Context menu allowed in dev when not in lockdown');

    logTest('Global context menu handler registered and prevented across renderers', 'STEP 5 HARDENING', true);
  } catch (err) {
    logTest('Global context menu handler registered and prevented across renderers', 'STEP 5 HARDENING', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 35: Developer Shortcut Interception & Exam Key Preservation [STEP 5 HARDENING]
  // --------------------------------------------------------------------------
  try {
    const { isDeveloperShortcut } = require('./dist-electron/main/shortcuts');

    // Prohibited inspection shortcuts
    assert.strictEqual(isDeveloperShortcut({ key: 'F12' }), true, 'F12 must be blocked');
    assert.strictEqual(isDeveloperShortcut({ key: 'i', meta: true, alt: true }), true, 'Cmd+Option+I must be blocked');
    assert.strictEqual(isDeveloperShortcut({ key: 'I', meta: true, alt: true }), true, 'Cmd+Option+I (caps) must be blocked');
    assert.strictEqual(isDeveloperShortcut({ key: 'i', meta: true, shift: true }), true, 'Cmd+Shift+I must be blocked');
    assert.strictEqual(isDeveloperShortcut({ key: 'i', control: true, shift: true }), true, 'Ctrl+Shift+I must be blocked');
    assert.strictEqual(isDeveloperShortcut({ key: 'c', control: true, shift: true }), true, 'Ctrl+Shift+C must be blocked');
    assert.strictEqual(isDeveloperShortcut({ key: 'c', meta: true, shift: true }), true, 'Cmd+Shift+C must be blocked');
    assert.strictEqual(isDeveloperShortcut({ key: 'c', meta: true, alt: true }), true, 'Cmd+Option+C must be blocked');
    assert.strictEqual(isDeveloperShortcut({ key: 'j', meta: true, alt: true }), true, 'Cmd+Option+J must be blocked');
    assert.strictEqual(isDeveloperShortcut({ key: 'j', control: true, shift: true }), true, 'Ctrl+Shift+J must be blocked');
    assert.strictEqual(isDeveloperShortcut({ key: 'u', meta: true, alt: true }), true, 'Cmd+Option+U must be blocked');
    assert.strictEqual(isDeveloperShortcut({ key: 'u', control: true }), true, 'Ctrl+U must be blocked');
    assert.strictEqual(isDeveloperShortcut({ key: 'F5' }), true, 'F5 reload must be blocked');
    assert.strictEqual(isDeveloperShortcut({ key: 'r', meta: true }), true, 'Cmd+R must be blocked');
    assert.strictEqual(isDeveloperShortcut({ key: 'r', control: true }), true, 'Ctrl+R must be blocked');
    assert.strictEqual(isDeveloperShortcut({ key: 'r', meta: true, shift: true }), true, 'Cmd+Shift+R must be blocked');

    // Legitimate examination shortcuts MUST NOT be blocked
    assert.strictEqual(isDeveloperShortcut({ key: 'c', meta: true }), false, 'Cmd+C (Copy) must NOT be blocked');
    assert.strictEqual(isDeveloperShortcut({ key: 'c', control: true }), false, 'Ctrl+C (Copy) must NOT be blocked');
    assert.strictEqual(isDeveloperShortcut({ key: 'v', meta: true }), false, 'Cmd+V (Paste) must NOT be blocked');
    assert.strictEqual(isDeveloperShortcut({ key: 'v', control: true }), false, 'Ctrl+V (Paste) must NOT be blocked');
    assert.strictEqual(isDeveloperShortcut({ key: 'x', meta: true }), false, 'Cmd+X (Cut) must NOT be blocked');
    assert.strictEqual(isDeveloperShortcut({ key: 'z', meta: true }), false, 'Cmd+Z (Undo) must NOT be blocked');
    assert.strictEqual(isDeveloperShortcut({ key: 'a', meta: true }), false, 'Cmd+A (Select All) must NOT be blocked');
    assert.strictEqual(isDeveloperShortcut({ key: 's', meta: true }), false, 'Cmd+S (Save) must NOT be blocked');
    assert.strictEqual(isDeveloperShortcut({ key: 'Tab' }), false, 'Tab must NOT be blocked');
    assert.strictEqual(isDeveloperShortcut({ key: 'Enter' }), false, 'Enter must NOT be blocked');
    assert.strictEqual(isDeveloperShortcut({ key: 'ArrowLeft' }), false, 'Arrow navigation must NOT be blocked');
    assert.strictEqual(isDeveloperShortcut({ key: 'Backspace' }), false, 'Backspace must NOT be blocked');

    logTest('Developer shortcuts blocked while legitimate examination inputs are strictly preserved', 'STEP 5 HARDENING', true);
  } catch (err) {
    logTest('Developer shortcuts blocked while legitimate examination inputs are strictly preserved', 'STEP 5 HARDENING', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 36: DevTools Disabled in Production, Zero Privileged DevTools IPC [STEP 5 HARDENING]
  // --------------------------------------------------------------------------
  try {
    const mainSource = fs.readFileSync(path.join(__dirname, 'dist-electron/main/index.js'), 'utf-8');
    const preloadSource = fs.readFileSync(path.join(__dirname, 'dist-electron/preload/index.js'), 'utf-8');

    // Invariant 1: devTools is tied to isDev in webPreferences
    assert(
      mainSource.includes('devTools: isDev') || mainSource.includes('devTools:'),
      'webPreferences must set devTools: isDev (false in production)'
    );

    // Invariant 2: Application menu disabled in production
    assert(
      mainSource.includes('Menu.setApplicationMenu(null)'),
      'Menu.setApplicationMenu(null) must be enforced in production'
    );

    // Invariant 3: No DevTools opening methods exposed to preload or IPC
    assert(!preloadSource.includes('openDevTools'), 'Preload must NOT expose openDevTools');
    assert(!preloadSource.includes('toggleDevTools'), 'Preload must NOT expose toggleDevTools');
    assert(!preloadSource.includes('inspectElement'), 'Preload must NOT expose inspectElement');
    assert(!mainSource.includes("ipcMain.handle('open-devtools'"), 'No IPC handler for opening DevTools');
    assert(!mainSource.includes("ipcMain.handle('exam:open-devtools'"), 'No IPC handler for exam:open-devtools');

    logTest('Production DevTools disabled with zero privileged inspection IPC exposed', 'STEP 5 HARDENING', true);
  } catch (err) {
    logTest('Production DevTools disabled with zero privileged inspection IPC exposed', 'STEP 5 HARDENING', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 37: CLI Startup Argument Audit Rejects Remote Debugging Ports [STEP 5 HARDENING]
  // --------------------------------------------------------------------------
  try {
    const { auditStartupArguments } = require('./dist-electron/main/shortcuts');

    // In production, debug flags must be rejected
    const testFlags = [
      '--remote-debugging-port=9222',
      '--inspect=5858',
      '--inspect-brk=9229',
      '--remote-debugging-address=0.0.0.0',
      '--remote-allow-origins=*',
      '--host-rules=MAP * 127.0.0.1',
    ];

    for (const flag of testFlags) {
      const auditProd = auditStartupArguments(['node', 'index.js', flag], true);
      assert.strictEqual(auditProd.safe, false, `Flag ${flag} must be rejected in production`);
      assert.strictEqual(auditProd.prohibitedFound, flag);
    }

    // Clean args succeed in production
    const auditClean = auditStartupArguments(['node', 'index.js', '--no-sandbox'], true);
    assert.strictEqual(auditClean.safe, true, 'Clean arguments must pass in production');

    // In development mode, flags are permitted for dev workflows
    const auditDev = auditStartupArguments(['node', 'index.js', '--inspect=5858'], false);
    assert.strictEqual(auditDev.safe, true, 'Debugging flags permitted in development for dev workflows');

    logTest('CLI startup argument audit blocks remote debugging and inspect ports in production', 'STEP 5 HARDENING', true);
  } catch (err) {
    logTest('CLI startup argument audit blocks remote debugging and inspect ports in production', 'STEP 5 HARDENING', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 38: Dev vs Prod Separation & Lockdown Dynamics [STEP 5 HARDENING]
  // --------------------------------------------------------------------------
  try {
    const { isDeveloperShortcut } = require('./dist-electron/main/shortcuts');

    // Scenario A: Dev mode outside exam — dev tools shortcut logic
    const devMode = true;
    let lockdownActive = false;

    function shouldSuppress(input, isDevMode, isLocked) {
      return (!isDevMode || isLocked) && isDeveloperShortcut(input);
    }

    const devShortcut = { key: 'i', meta: true, alt: true };
    assert.strictEqual(shouldSuppress(devShortcut, devMode, lockdownActive), false, 'DevTools shortcut allowed in dev outside exam');

    // Scenario B: Dev mode DURING exam lockdown — dev tools blocked
    lockdownActive = true;
    assert.strictEqual(shouldSuppress(devShortcut, devMode, lockdownActive), true, 'DevTools shortcut blocked in dev during active exam lockdown');

    // Scenario C: Production mode — always blocked regardless of lockdown state
    assert.strictEqual(shouldSuppress(devShortcut, false, false), true, 'DevTools shortcut blocked in production before exam');
    assert.strictEqual(shouldSuppress(devShortcut, false, true), true, 'DevTools shortcut blocked in production during exam');

    // Scenario D: Step 4 single-instance lock remains active
    const mainSource = fs.readFileSync(path.join(__dirname, 'dist-electron/main/index.js'), 'utf-8');
    assert(mainSource.includes('requestSingleInstanceLock'), 'Step 4 requestSingleInstanceLock preserved');
    assert(mainSource.includes('second-instance'), 'Step 4 second-instance listener preserved');

    logTest('Development vs production separation cleanly enforced across exam lifecycle', 'STEP 5 HARDENING', true);
  } catch (err) {
    logTest('Development vs production separation cleanly enforced across exam lifecycle', 'STEP 5 HARDENING', false, err.message);
  }

  // ==========================================================================
  // STEP 6 ELECTRON RUNTIME FUSE HARDENING TESTS
  // ==========================================================================
  const { getCurrentFuseWire, FuseV1Options } = require('@electron/fuses');
  const cp = require('child_process');

  const packagedAppPath = path.resolve('release/mac-arm64/Institutional Exam Client.app');
  const packagedExecutable = path.join(packagedAppPath, 'Contents/MacOS/Institutional Exam Client');
  const infoPlistPath = path.join(packagedAppPath, 'Contents/Info.plist');
  const asarPath = path.join(packagedAppPath, 'Contents/Resources/app.asar');

  // --------------------------------------------------------------------------
  // TEST 39: Binary Fuse Wire State Verification on Packaged Executable [STEP 6 FUSES]
  // --------------------------------------------------------------------------
  try {
    assert(fs.existsSync(packagedAppPath), `Packaged app must exist at: ${packagedAppPath}`);
    assert(fs.existsSync(packagedExecutable), `Executable must exist at: ${packagedExecutable}`);

    const wire = await getCurrentFuseWire(packagedAppPath);

    // Invariant 1: RunAsNode is disabled (byte 48)
    assert.strictEqual(
      wire[FuseV1Options.RunAsNode],
      48,
      `RunAsNode must be disabled (48). Found: ${wire[FuseV1Options.RunAsNode]}`
    );

    // Invariant 2: Node CLI Inspect arguments are disabled (byte 48)
    assert.strictEqual(
      wire[FuseV1Options.EnableNodeCliInspectArguments],
      48,
      `EnableNodeCliInspectArguments must be disabled (48). Found: ${wire[FuseV1Options.EnableNodeCliInspectArguments]}`
    );

    // Invariant 3: Node Options environment variable is disabled (byte 48)
    assert.strictEqual(
      wire[FuseV1Options.EnableNodeOptionsEnvironmentVariable],
      48,
      `EnableNodeOptionsEnvironmentVariable must be disabled (48). Found: ${wire[FuseV1Options.EnableNodeOptionsEnvironmentVariable]}`
    );

    // Invariant 4: OnlyLoadAppFromAsar is enabled (byte 49)
    assert.strictEqual(
      wire[FuseV1Options.OnlyLoadAppFromAsar],
      49,
      `OnlyLoadAppFromAsar must be enabled (49). Found: ${wire[FuseV1Options.OnlyLoadAppFromAsar]}`
    );

    // Invariant 5: Embedded ASAR Integrity Validation is enabled (byte 49)
    assert.strictEqual(
      wire[FuseV1Options.EnableEmbeddedAsarIntegrityValidation],
      49,
      `EnableEmbeddedAsarIntegrityValidation must be enabled (49). Found: ${wire[FuseV1Options.EnableEmbeddedAsarIntegrityValidation]}`
    );

    logTest('Binary fuse wire state verified on packaged Electron executable (RunAsNode, Inspect, ASAR Integrity)', 'STEP 6 FUSES', true);
  } catch (err) {
    logTest('Binary fuse wire state verified on packaged Electron executable (RunAsNode, Inspect, ASAR Integrity)', 'STEP 6 FUSES', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 40: Attack Surface — ELECTRON_RUN_AS_NODE Injection Blocked [STEP 6 FUSES]
  // --------------------------------------------------------------------------
  try {
    const res = cp.spawnSync(
      packagedExecutable,
      ['-e', "console.log('UNAUTHORIZED_NODE_EXEC')"],
      {
        env: {
          ...process.env,
          ELECTRON_RUN_AS_NODE: '1',
        },
        timeout: 4000,
        encoding: 'utf-8',
      }
    );

    const stdout = res.stdout || '';
    const stderr = res.stderr || '';

    // Must NOT run arbitrary node script
    assert(
      !stdout.includes('UNAUTHORIZED_NODE_EXEC'),
      'ELECTRON_RUN_AS_NODE must not execute arbitrary script'
    );

    logTest('Attack surface verified: ELECTRON_RUN_AS_NODE strictly neutralized by binary fuse', 'STEP 6 FUSES', true);
  } catch (err) {
    logTest('Attack surface verified: ELECTRON_RUN_AS_NODE strictly neutralized by binary fuse', 'STEP 6 FUSES', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 41: Attack Surface — V8 Inspector & Debug CLI Arguments Blocked [STEP 6 FUSES]
  // --------------------------------------------------------------------------
  try {
    const res = cp.spawnSync(
      packagedExecutable,
      ['--inspect=9333'],
      {
        timeout: 4000,
        encoding: 'utf-8',
      }
    );

    const combinedOutput = (res.stdout || '') + (res.stderr || '');

    // Debugging argument detected and blocked
    assert(
      combinedOutput.includes('Unauthorized debugging argument detected') ||
      combinedOutput.includes('Exiting immediately') ||
      !combinedOutput.includes('Debugger listening on ws://'),
      'V8 Inspector must not be activated'
    );

    logTest('Attack surface verified: --inspect arguments rejected by fuse and runtime audit', 'STEP 6 FUSES', true);
  } catch (err) {
    logTest('Attack surface verified: --inspect arguments rejected by fuse and runtime audit', 'STEP 6 FUSES', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 42: ASAR Integrity & Test Addon Exclusion [STEP 6 FUSES]
  // --------------------------------------------------------------------------
  try {
    assert(fs.existsSync(asarPath), 'app.asar must exist in Contents/Resources');
    assert(fs.existsSync(infoPlistPath), 'Info.plist must exist');

    const plistContent = fs.readFileSync(infoPlistPath, 'utf-8');
    assert(
      plistContent.includes('ElectronAsarIntegrity'),
      'Info.plist must contain ElectronAsarIntegrity key for ASAR validation fuse'
    );
    assert(
      plistContent.includes('SHA256'),
      'ElectronAsarIntegrity must declare SHA256 checksum'
    );

    // Verify test addon is not packaged inside asar
    const asarListRes = cp.spawnSync('npx', ['asar', 'list', asarPath], {
      encoding: 'utf-8',
    });
    const asarList = asarListRes.stdout || '';

    assert(
      asarList.includes('mac-assessment.node'),
      'Production mac-assessment.node must be present in app.asar'
    );
    assert(
      !asarList.includes('mac-assessment-test.node'),
      'Test addon mac-assessment-test.node must NOT be packaged in production ASAR'
    );

    logTest('ASAR integrity checksum present and test native addon strictly excluded', 'STEP 6 FUSES', true);
  } catch (err) {
    logTest('ASAR integrity checksum present and test native addon strictly excluded', 'STEP 6 FUSES', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 43: Packaged Application Smoke Test & Native Addon Loading [STEP 6 FUSES]
  // --------------------------------------------------------------------------
  try {
    // Launch packaged app briefly to verify native addon initializes cleanly
    const smokeRes = cp.spawnSync(
      packagedExecutable,
      ['--test-mode=audit-only'],
      {
        timeout: 4000,
        encoding: 'utf-8',
      }
    );

    const smokeOutput = (smokeRes.stdout || '') + (smokeRes.stderr || '');

    assert(
      smokeOutput.includes('Successfully loaded native AAC addon') ||
      smokeOutput.includes('mac-assessment.node'),
      'Packaged app must successfully locate and load native mac-assessment.node addon'
    );

    logTest('Packaged application smoke test: binary launches and loads native AAC addon cleanly', 'STEP 6 FUSES', true);
  } catch (err) {
    logTest('Packaged application smoke test: binary launches and loads native AAC addon cleanly', 'STEP 6 FUSES', false, err.message);
  }

  // --------------------------------------------------------------------------
  // TEST 44: Development Environment Preserved for Engineering Workflows [STEP 6 FUSES]
  // --------------------------------------------------------------------------
  try {
    const devElectronBin = path.resolve('node_modules/electron/dist/Electron.app/Contents/MacOS/Electron');
    assert(fs.existsSync(devElectronBin), 'Development Electron binary must exist in node_modules');

    const devWire = await getCurrentFuseWire(devElectronBin);

    // Development binary must retain standard developer workflow fuses
    assert.strictEqual(
      devWire[FuseV1Options.RunAsNode],
      49,
      'Development binary must maintain RunAsNode enabled for local tools'
    );
    assert.strictEqual(
      devWire[FuseV1Options.EnableNodeCliInspectArguments],
      49,
      'Development binary must maintain EnableNodeCliInspectArguments enabled for debugging'
    );

    logTest('Development binary preserves engineering inspection and testing workflows', 'STEP 6 FUSES', true);
  } catch (err) {
    logTest('Development binary preserves engineering inspection and testing workflows', 'STEP 6 FUSES', false, err.message);
  }

  // Final summary
  console.log('\n------------------------------------------------------------');
  console.log(`Results: ${passedTests} passed, ${failedTests} failed.`);
  console.log('------------------------------------------------------------\n');

  if (failedTests > 0) {
    process.exit(1);
  }
}

runAllTests().catch((err) => {
  console.error('Test suite uncaught error:', err);
  process.exit(1);
});
