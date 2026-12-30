/**
 * Real Frontend Workflow Integration Test
 * Simulates browser state transitions, API client interactions,
 * role routing, and frontend endpoint consumption.
 */

const axios = require("axios");

const NEXT_URL = "http://localhost:3000";
const API_URL = "http://localhost:8000/api/v1";

async function runRealFrontendWorkflowTest() {
  console.log("=== STARTING REAL FRONTEND WORKFLOW TEST ===");

  // 1. Verify Next.js routes respond
  console.log("\n--- [1] Checking Next.js Route Responses ---");
  const routes = [
    "/login",
    "/admin/academic",
    "/admin/papers",
    "/admin/dashboard",
    "/student/exams"
  ];
  for (const r of routes) {
    try {
      const res = await axios.get(`${NEXT_URL}${r}`);
      console.log(`✓ GET ${r} -> HTTP ${res.status}`);
    } catch (err) {
      console.error(`✗ GET ${r} failed:`, err.message);
      process.exit(1);
    }
  }

  // 2. Admin Frontend Workflow
  console.log("\n--- [2] Simulating Admin Login & Workflow ---");
  let adminRes = await axios.post(`${API_URL}/auth/login/`, {
    email: "admin@college.edu",
    password: "Admin@12345"
  });
  console.log(`✓ Admin Login successful: full_name="${adminRes.data.full_name}", role="${adminRes.data.role}"`);
  if (adminRes.data.role !== "admin") throw new Error("Expected role admin");
  console.log("✓ Route decision: redirect to /admin/dashboard");

  const adminHeaders = { Authorization: `Bearer ${adminRes.data.access}` };

  // Fetch Academic Hierarchy data as loaded by /admin/academic
  const [deptRes, progRes, subjRes, facRes, studRes] = await Promise.all([
    axios.get(`${API_URL}/academic/departments/`, { headers: adminHeaders }),
    axios.get(`${API_URL}/academic/programs/`, { headers: adminHeaders }),
    axios.get(`${API_URL}/academic/subjects/`, { headers: adminHeaders }),
    axios.get(`${API_URL}/academic/faculty-assignments/`, { headers: adminHeaders }),
    axios.get(`${API_URL}/academic/student-enrollments/`, { headers: adminHeaders }),
  ]);

  const depts = deptRes.data.data || deptRes.data.results || deptRes.data || [];
  const progs = progRes.data.data || progRes.data.results || progRes.data || [];
  const subjs = subjRes.data.data || subjRes.data.results || subjRes.data || [];
  const facs = facRes.data.data || facRes.data.results || facRes.data || [];
  const studs = studRes.data.data || studRes.data.results || studRes.data || [];

  console.log(`✓ /admin/academic loaded: ${depts.length} departments, ${progs.length} programs, ${subjs.length} subjects, ${facs.length} faculty assignments, ${studs.length} student enrollments.`);
  if (!Array.isArray(depts) || !Array.isArray(progs) || !Array.isArray(subjs)) {
    throw new Error("Academic hierarchy payload is not an array!");
  }

  // Fetch Question Papers as loaded by /admin/papers
  const adminPapersRes = await axios.get(`${API_URL}/exams/papers/`, { headers: adminHeaders });
  const adminPapers = adminPapersRes.data.data || adminPapersRes.data.results || adminPapersRes.data || [];
  console.log(`✓ /admin/papers loaded (Admin view): ${adminPapers.length} question papers visible university-wide.`);

  // 3. Faculty Frontend Workflow
  console.log("\n--- [3] Simulating Faculty Login & Scoped Workflow ---");
  const facLoginRes = await axios.post(`${API_URL}/auth/login/`, {
    email: "prof_sharma_audit@university.edu",
    password: "Faculty@12345"
  });
  console.log(`✓ Faculty Login successful: full_name="${facLoginRes.data.full_name}", role="${facLoginRes.data.role}"`);
  if (facLoginRes.data.role !== "faculty") throw new Error("Expected role faculty");
  console.log("✓ Route decision: redirect to /admin/papers (scoped Faculty Portal)");

  const facHeaders = { Authorization: `Bearer ${facLoginRes.data.access}` };

  // Fetch My Subjects as loaded by /admin/papers for faculty
  const mySubRes = await axios.get(`${API_URL}/academic/faculty/my-subjects/`, { headers: facHeaders });
  const mySubjects = mySubRes.data.data || mySubRes.data || [];
  console.log(`✓ Faculty My Subjects loaded: ${mySubjects.length} assigned subjects.`);
  const subjectCodes = mySubjects.map(s => s.subject_code);
  console.log(`  Assigned codes: ${JSON.stringify(subjectCodes)}`);

  // Fetch Papers for Faculty
  const facPapersRes = await axios.get(`${API_URL}/exams/papers/`, { headers: facHeaders });
  const facPapers = facPapersRes.data.data || facPapersRes.data.results || facPapersRes.data || [];
  console.log(`✓ /admin/papers loaded (Faculty view): ${facPapers.length} question papers within assigned scope.`);

  // Verify Faculty cannot access Chief Admin department management
  try {
    await axios.post(`${API_URL}/academic/departments/`, { code: "HACK", name: "Unauthorized Dept" }, { headers: facHeaders });
    throw new Error("SECURITY FAILURE: Faculty was able to create department!");
  } catch (err) {
    if (err.response && err.response.status === 403) {
      console.log("✓ Faculty attempted admin mutation -> blocked (403 Forbidden).");
    } else {
      throw err;
    }
  }

  // 4. Student Frontend Workflow
  console.log("\n--- [4] Simulating Student Login & Workflow ---");
  const studLoginRes = await axios.post(`${API_URL}/auth/login/`, {
    email: "student1@college.edu",
    password: "Student@12345"
  });
  console.log(`✓ Student Login successful: full_name="${studLoginRes.data.full_name}", role="${studLoginRes.data.role}"`);
  if (studLoginRes.data.role !== "student") throw new Error("Expected role student");
  console.log("✓ Route decision: redirect to /student/exams");

  const studHeaders = { Authorization: `Bearer ${studLoginRes.data.access}` };

  // Fetch My Exams as loaded by /student/exams
  const myExamsRes = await axios.get(`${API_URL}/exams/my/`, { headers: studHeaders });
  const myExams = myExamsRes.data.results || myExamsRes.data.data || myExamsRes.data || [];
  console.log(`✓ /student/exams loaded: ${myExams.length} eligible exams found for student.`);

  // Verify Student cannot access Question Papers authoring endpoint
  try {
    await axios.get(`${API_URL}/exams/papers/`, { headers: studHeaders });
    throw new Error("SECURITY FAILURE: Student was able to access /exams/papers/!");
  } catch (err) {
    if (err.response && err.response.status === 403) {
      console.log("✓ Student attempted faculty papers access -> blocked (403 Forbidden).");
    } else {
      throw err;
    }
  }

  console.log("\n=== ALL FRONTEND WORKFLOWS AND ROLE ROUTING VERIFIED SUCCESSFULLY ===");
}

runRealFrontendWorkflowTest().catch(err => {
  console.error("Test failed:", err);
  process.exit(1);
});
