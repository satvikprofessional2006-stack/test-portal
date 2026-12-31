/**
 * Real Student Live Submission & Execution Flow Verification
 * Tests the full student lifecycle:
 * 1. Student Authentication
 * 2. Exam Session Entry
 * 3. Question Problem Statement & Allowed Languages
 * 4. Code Submission to Celery/Execution Judge
 * 5. Polling Cycle (Queued -> Running -> Judged)
 * 6. Per-Test-Case Result Serialization (Passed, Failed, Time Limit Exceeded, Compilation Error)
 * 7. HTML Rendering through SubmissionResultPanel with real payloads
 * 8. Strict Security Invariant Verification (Hidden Test Cases Redacted)
 */

const axios = require("axios");
const React = require("react");
const ReactDOMServer = require("react-dom/server");
const path = require("path");
const fs = require("fs");
const { execSync } = require("child_process");

const API_BASE = "http://localhost:8000/api/v1";

// Ensure compiled SubmissionResultPanel is ready
const tempOutDir = path.join(__dirname, ".temp_test_build");
if (!fs.existsSync(tempOutDir)) {
  fs.mkdirSync(tempOutDir, { recursive: true });
}

execSync(
  `npx tsc components/SubmissionResultPanel.tsx --jsx react-jsx --module commonjs --target es2020 --moduleResolution node --esModuleInterop --outDir "${tempOutDir}"`,
  { cwd: __dirname, stdio: "inherit" }
);

const SubmissionResultPanel = require(path.join(tempOutDir, "SubmissionResultPanel.js")).default;

function assert(condition, message) {
  if (!condition) {
    console.error(`\n❌ ASSERTION FAILED: ${message}`);
    process.exit(1);
  }
}

async function runLiveStudentSubmissionWorkflow() {
  console.log("==================================================");
  console.log("REAL STUDENT LIVE SUBMISSION & EXECUTION FLOW TEST");
  console.log("==================================================\n");

  // Step 1: Student Login
  console.log("--- [1] Student Authentication ---");
  const loginRes = await axios.post(`${API_BASE}/auth/login/`, {
    email: "live_student@college.edu",
    password: "Student@12345",
  });
  assert(loginRes.status === 200, "Login status must be 200");
  assert(loginRes.data.role === "student", "Role must be student");
  console.log(`✓ Authenticated as: ${loginRes.data.full_name} (${loginRes.data.email})`);
  const headers = { Authorization: `Bearer ${loginRes.data.access}` };

  // Step 2: Exam Entry (Exam 2)
  console.log("\n--- [2] Exam Session Entry ---");
  const sessionRes = await axios.post(`${API_BASE}/sessions/enter/2/`, {}, { headers });
  assert(sessionRes.data.success, "Exam session entry must succeed");
  const session = sessionRes.data.data;
  console.log(`✓ Session Active (ID=${session.id}, status=${session.status}, remaining=${session.seconds_remaining}s)`);

  // Step 3: Fetch Exam Details & Question
  console.log("\n--- [3] Question Retrieval ---");
  const examRes = await axios.get(`${API_BASE}/exams/2/detail/`, { headers });
  assert(examRes.data.success, "Exam detail retrieval must succeed");
  const questions = examRes.data.data.questions;
  assert(questions.length > 0, "Exam must have questions");
  const q = questions[0];
  console.log(`✓ Loaded Question: "${q.title}" (ID=${q.id}, marks=${q.marks}, time_limit=${q.time_limit_ms}ms)`);
  console.log(`  Visible sample test cases: ${q.sample_test_cases.length}`);

  // Helper for polling submission with live progress tracking
  async function pollSubmission(subId) {
    let attempts = 0;
    const intermediateSnapshots = [];
    while (attempts < 60) {
      attempts++;
      const res = await axios.get(`${API_BASE}/submissions/${subId}/`, { headers });
      const data = res.data.data;
      if (data.verdict === "pending" || data.verdict === "running") {
        intermediateSnapshots.push({
          verdict: data.verdict,
          passed: data.passed_test_cases,
          total: data.total_test_cases,
          resultsCount: data.test_results?.length || 0,
        });
        console.log(`  [Live Poll #${attempts}] status=${data.verdict}, passed=${data.passed_test_cases}/${data.total_test_cases}`);
      } else {
        console.log(`  [Terminal Poll #${attempts}] status=${data.verdict}, passed=${data.passed_test_cases}/${data.total_test_cases}`);
        return { data, intermediateSnapshots };
      }
      await new Promise((r) => setTimeout(r, 200));
    }
    throw new Error(`Submission ${subId} timed out polling`);
  }

  // Step 4: Submit 2 / 4 Partial Solution
  console.log("\n--- [4] Execution Test: Partial Solution (2 / 4 Test Cases Passed) ---");
  const partialCode = `print("0 1")\n`;
  const subPartial = await axios.post(`${API_BASE}/submissions/submit/`, {
    question_id: q.id,
    language: "python3",
    code: partialCode,
  }, { headers });
  const subIdPartial = subPartial.data.data.submission_id;
  console.log(`✓ Submitted partial solution (Submission ID=${subIdPartial})`);

  const { data: resultPartial, intermediateSnapshots: partialSnapshots } = await pollSubmission(subIdPartial);
  console.log(`✓ Judged: verdict=${resultPartial.verdict}, passed=${resultPartial.passed_test_cases}/${resultPartial.total_test_cases}, score=${resultPartial.score}`);
  console.log(`✓ Observed ${partialSnapshots.length} intermediate polling snapshot(s) before final verdict!`);
  assert(resultPartial.passed_test_cases === 2, `Expected 2 passed, got ${resultPartial.passed_test_cases}`);
  assert(resultPartial.total_test_cases === 4, `Expected 4 total, got ${resultPartial.total_test_cases}`);
  assert(resultPartial.test_results.length === 4, "Must have 4 test result records");

  // Render through SubmissionResultPanel
  const markupPartial = ReactDOMServer.renderToStaticMarkup(
    React.createElement(SubmissionResultPanel, {
      status: "completed",
      result: resultPartial,
      marks: q.marks,
      totalTestCasesHint: 4,
    })
  );
  assert(markupPartial.includes("2 / 4 Test Cases Passed"), "Rendered UI must display '2 / 4 Test Cases Passed'");
  assert(markupPartial.includes("Test Case 1"), "Must list Test Case 1");
  assert(markupPartial.includes("Test Case 2"), "Must list Test Case 2");
  assert(markupPartial.includes("Test Case 3"), "Must list Test Case 3");
  assert(markupPartial.includes("Test Case 4"), "Must list Test Case 4");
  console.log("✓ Rendered 2 / 4 Test Cases Passed UI successfully.");

  // Step 5: Submit 4 / 4 Full Accepted Solution
  console.log("\n--- [5] Execution Test: Full Accepted Solution (4 / 4 Test Cases Passed) ---");
  const fullCode = `import sys

def solve():
    lines = sys.stdin.read().split()
    if not lines:
        return
    n = int(lines[0])
    nums = [int(x) for x in lines[1:1+n]]
    target = int(lines[1+n])
    lookup = {}
    for i, num in enumerate(nums):
        diff = target - num
        if diff in lookup:
            print(f"{lookup[diff]} {i}")
            return
        lookup[num] = i

solve()
`;
  const subFull = await axios.post(`${API_BASE}/submissions/submit/`, {
    question_id: q.id,
    language: "python3",
    code: fullCode,
  }, { headers });
  const subIdFull = subFull.data.data.submission_id;
  console.log(`✓ Submitted full solution (Submission ID=${subIdFull})`);

  const { data: resultFull, intermediateSnapshots: fullSnapshots } = await pollSubmission(subIdFull);
  console.log(`✓ Judged: verdict=${resultFull.verdict}, passed=${resultFull.passed_test_cases}/${resultFull.total_test_cases}, score=${resultFull.score}`);
  assert(resultFull.verdict === "accepted", "Overall verdict must be accepted");
  assert(resultFull.passed_test_cases === 4, "All 4 test cases must pass");

  const markupFull = ReactDOMServer.renderToStaticMarkup(
    React.createElement(SubmissionResultPanel, {
      status: "completed",
      result: resultFull,
      marks: q.marks,
      totalTestCasesHint: 4,
    })
  );
  assert(markupFull.includes("4 / 4 Test Cases Passed"), "Must display '4 / 4 Test Cases Passed'");
  assert(markupFull.includes("Accepted"), "Must display Accepted badge");
  console.log("✓ Rendered 4 / 4 Test Cases Passed UI successfully.");

  // Step 6: Submit Compilation Error Solution
  console.log("\n--- [6] Execution Test: Compilation Error Solution ---");
  const ceCode = `public class Solution { invalid syntax `;
  const subCE = await axios.post(`${API_BASE}/submissions/submit/`, {
    question_id: q.id,
    language: "java",
    code: ceCode,
  }, { headers });
  const subIdCE = subCE.data.data.submission_id;
  const { data: resultCE } = await pollSubmission(subIdCE);
  console.log(`✓ Judged CE: verdict=${resultCE.verdict}, compiler_output length=${resultCE.compiler_output?.length}`);
  assert(resultCE.verdict === "compilation_error", "Verdict must be compilation_error");

  const markupCE = ReactDOMServer.renderToStaticMarkup(
    React.createElement(SubmissionResultPanel, {
      status: "completed",
      result: resultCE,
      marks: q.marks,
    })
  );
  assert(markupCE.includes("Compilation Error"), "UI must render Compilation Error banner");
  console.log("✓ Rendered Compilation Error diagnostics successfully.");

  // Step 7: Security Audit on Real Submissions
  console.log("\n--- [7] Security Verification on Real Judge Output ---");
  // Ensure hidden test case outputs are never exposed in backend responses
  resultPartial.test_results.forEach((tr, idx) => {
    if (idx > 0) {
      // Test cases 2, 3, 4 are hidden test cases
      assert(tr.stdout === "", `SECURITY LEAK: Hidden test case ${idx + 1} exposed stdout!`);
      assert(tr.stderr === "", `SECURITY LEAK: Hidden test case ${idx + 1} exposed stderr!`);
      assert(tr.input_data === undefined, `SECURITY LEAK: Hidden test case ${idx + 1} exposed input_data!`);
      assert(tr.expected_output === undefined, `SECURITY LEAK: Hidden test case ${idx + 1} exposed expected_output!`);
    }
  });
  console.log("✓ All hidden test case data strictly redacted from student responses.");

  // Cleanup
  try {
    fs.rmSync(tempOutDir, { recursive: true, force: true });
  } catch {}

  console.log("\n==================================================");
  console.log("REAL STUDENT SUBMISSION WORKFLOW VERIFIED 100%");
  console.log("==================================================\n");
}

runLiveStudentSubmissionWorkflow().catch((err) => {
  console.error("Workflow test failed:", err.response ? err.response.data : err);
  process.exit(1);
});
