"""
Comprehensive Test Suite for Expanded Language Profiles & Compiler/Judge Validation.

Validates the full lifecycle for:
- Go
- Rust
- C#
- Kotlin
- TypeScript
- R
- PHP
- SQL / MySQL
- Django Framework / Application Judge

Covers:
- Valid programs (Accepted)
- Wrong answer detection
- Compilation / Transpilation error detection
- Runtime panic / exception detection
- Time Limit Exceeded (TLE)
- Security & statement restrictions (Forbidden SQL operations)
- Sandbox isolation between submissions
- Aggregation and score calculation
"""

from django.test import TestCase, override_settings
from execution.sandbox import execute, judge
from execution.sql_judge import execute_sql, validate_sql_query
from execution.django_judge import execute_django


class ExpandedLanguageJudgeTests(TestCase):

    # ── GO TESTS ─────────────────────────────────────────────────────────────

    def test_01_go_valid(self):
        code = """package main
import "fmt"
func main() {
    fmt.Println("42")
}"""
        res = execute(language="go", code=code)
        self.assertEqual(
            res.verdict,
            "accepted",
            msg=(
                f"verdict={res.verdict!r}, "
                f"stderr={res.stderr!r}, "
                f"compiler={res.compiler_output!r}"
            ),
        )
        self.assertEqual(res.stdout.strip(), "42")

    def test_02_go_wrong_answer(self):
        code = """package main
import "fmt"
func main() {
    fmt.Println("wrong")
}"""
        tc = [{"id": 1, "input_data": "", "expected_output": "42", "is_hidden": False}]
        results = judge(language="go", code=code, test_cases=tc)
        self.assertEqual(results[0]["verdict"], "wrong_answer")

    def test_03_go_compile_error(self):
        code = """package main
func main() {
    fmt.Println(undeclaredVariable)
}"""
        res = execute(language="go", code=code)
        self.assertEqual(res.verdict, "compilation_error")
        self.assertTrue(len(res.compiler_output) > 0)

    def test_04_go_runtime_error(self):
        code = """package main
func main() {
    var p *int
    *p = 42
}"""
        res = execute(language="go", code=code)
        self.assertEqual(res.verdict, "runtime_error")

    def test_05_go_timeout(self):
        code = """package main
func main() {
    for {}
}"""
        res = execute(language="go", code=code, time_limit_ms=1000)
        self.assertEqual(res.verdict, "tle")

    # ── RUST TESTS ───────────────────────────────────────────────────────────

    def test_06_rust_valid(self):
        code = """fn main() {
    println!("42");
}"""
        res = execute(language="rust", code=code)
        self.assertEqual(res.verdict, "accepted")
        self.assertEqual(res.stdout.strip(), "42")

    def test_07_rust_wrong_answer(self):
        code = """fn main() {
    println!("wrong");
}"""
        tc = [{"id": 1, "input_data": "", "expected_output": "42", "is_hidden": False}]
        results = judge(language="rust", code=code, test_cases=tc)
        self.assertEqual(results[0]["verdict"], "wrong_answer")

    def test_08_rust_compile_error(self):
        code = """fn main() {
    let x: i32 = "cannot assign string to i32";
}"""
        res = execute(language="rust", code=code)
        self.assertEqual(res.verdict, "compilation_error")
        self.assertTrue(len(res.compiler_output) > 0)

    def test_09_rust_runtime_error(self):
        code = """fn main() {
    panic!("intentional panic");
}"""
        res = execute(language="rust", code=code)
        self.assertEqual(res.verdict, "runtime_error")

    def test_10_rust_timeout(self):
        code = """fn main() {
    loop {}
}"""
        res = execute(language="rust", code=code, time_limit_ms=1000)
        self.assertEqual(res.verdict, "tle")

    # ── C# TESTS ─────────────────────────────────────────────────────────────

    def test_11_csharp_valid(self):
        code = """using System;
class Program {
    static void Main() {
        Console.WriteLine("42");
    }
}"""
        res = execute(language="csharp", code=code)
        self.assertEqual(
            res.verdict,
            "accepted",
            msg=f"verdict={res.verdict!r}, stderr={res.stderr!r}, compiler={res.compiler_output!r}",
        )
        self.assertEqual(res.stdout.strip(), "42")

    def test_12_csharp_wrong_answer(self):
        code = """using System;
class Program {
    static void Main() {
        Console.WriteLine("wrong");
    }
}"""
        tc = [{"id": 1, "input_data": "", "expected_output": "42", "is_hidden": False}]
        results = judge(language="csharp", code=code, test_cases=tc)
        self.assertEqual(
            results[0]["verdict"],
            "wrong_answer",
            msg=f"verdict={results[0].get('verdict')!r}, stderr={results[0].get('stderr')!r}, compiler={results[0].get('compiler_output')!r}",
        )

    def test_13_csharp_compile_error(self):
        code = """using System;
class Program {
    static void Main() {
        int x = "not an int";
    }
}"""
        res = execute(language="csharp", code=code)
        self.assertEqual(res.verdict, "compilation_error")
        self.assertTrue(len(res.compiler_output) > 0)

    def test_14_csharp_runtime_error(self):
        code = """using System;
class Program {
    static void Main() {
        throw new Exception("Explicit C# crash");
    }
}"""
        res = execute(language="csharp", code=code)
        self.assertEqual(
            res.verdict,
            "runtime_error",
            msg=f"verdict={res.verdict!r}, stderr={res.stderr!r}, compiler={res.compiler_output!r}",
        )

    def test_15_csharp_timeout(self):
        code = """using System;
class Program {
    static void Main() {
        while (true) {}
    }
}"""
        res = execute(language="csharp", code=code, time_limit_ms=1000)
        self.assertEqual(
            res.verdict,
            "tle",
            msg=f"verdict={res.verdict!r}, stderr={res.stderr!r}, compiler={res.compiler_output!r}",
        )

    # ── KOTLIN TESTS ─────────────────────────────────────────────────────────

    def test_16_kotlin_valid(self):
        code = """fun main() {
    println("42")
}"""
        res = execute(language="kotlin", code=code)
        self.assertEqual(res.verdict, "accepted")
        self.assertEqual(res.stdout.strip(), "42")

    def test_17_kotlin_wrong_answer(self):
        code = """fun main() {
    println("wrong")
}"""
        tc = [{"id": 1, "input_data": "", "expected_output": "42", "is_hidden": False}]
        results = judge(language="kotlin", code=code, test_cases=tc)
        self.assertEqual(results[0]["verdict"], "wrong_answer")

    def test_18_kotlin_compile_error(self):
        code = """fun main() {
    val x: Int = "not an int"
}"""
        res = execute(language="kotlin", code=code)
        self.assertEqual(res.verdict, "compilation_error")
        self.assertTrue(len(res.compiler_output) > 0)

    def test_19_kotlin_runtime_error(self):
        code = """fun main() {
    throw RuntimeException("Kotlin crash")
}"""
        res = execute(language="kotlin", code=code)
        self.assertEqual(res.verdict, "runtime_error")

    def test_20_kotlin_timeout(self):
        code = """fun main() {
    while (true) {}
}"""
        res = execute(language="kotlin", code=code, time_limit_ms=1000)
        self.assertEqual(res.verdict, "tle")

    # ── TYPESCRIPT TESTS ─────────────────────────────────────────────────────

    def test_21_typescript_valid(self):
        code = """const answer: number = 42;
console.log(answer);"""
        res = execute(language="typescript", code=code)
        self.assertEqual(res.verdict, "accepted")
        self.assertEqual(res.stdout.strip(), "42")

    def test_22_typescript_wrong_answer(self):
        code = """const answer: number = 0;
console.log(answer);"""
        tc = [{"id": 1, "input_data": "", "expected_output": "42", "is_hidden": False}]
        results = judge(language="typescript", code=code, test_cases=tc)
        self.assertEqual(results[0]["verdict"], "wrong_answer")

    def test_23_typescript_transpile_error(self):
        code = """const answer: number = "not a number";"""
        res = execute(language="typescript", code=code)
        self.assertEqual(res.verdict, "compilation_error")
        self.assertTrue(len(res.compiler_output) > 0)

    def test_24_typescript_runtime_error(self):
        code = """throw new Error("TS runtime exception");"""
        res = execute(language="typescript", code=code)
        self.assertEqual(res.verdict, "runtime_error")

    def test_25_typescript_timeout(self):
        code = """while (true) {}"""
        res = execute(language="typescript", code=code, time_limit_ms=1000)
        self.assertEqual(res.verdict, "tle")

    # ── R TESTS ──────────────────────────────────────────────────────────────

    def test_26_r_valid(self):
        code = """cat("42\n")"""
        res = execute(language="r", code=code)
        self.assertEqual(res.verdict, "accepted")
        self.assertEqual(res.stdout.strip(), "42")

    def test_27_r_wrong_answer(self):
        code = """cat("0\n")"""
        tc = [{"id": 1, "input_data": "", "expected_output": "42", "is_hidden": False}]
        results = judge(language="r", code=code, test_cases=tc)
        self.assertEqual(results[0]["verdict"], "wrong_answer")

    def test_28_r_runtime_error(self):
        code = """stop("R explicit error")"""
        res = execute(language="r", code=code)
        self.assertEqual(res.verdict, "runtime_error")

    def test_29_r_timeout(self):
        code = """repeat {}"""
        res = execute(language="r", code=code, time_limit_ms=1000)
        self.assertEqual(res.verdict, "tle")

    # ── PHP TESTS ────────────────────────────────────────────────────────────

    def test_30_php_valid(self):
        code = """<?php echo "42\n";"""
        res = execute(language="php", code=code)
        self.assertEqual(res.verdict, "accepted")
        self.assertEqual(res.stdout.strip(), "42")

    def test_31_php_wrong_answer(self):
        code = """<?php echo "0\n";"""
        tc = [{"id": 1, "input_data": "", "expected_output": "42", "is_hidden": False}]
        results = judge(language="php", code=code, test_cases=tc)
        self.assertEqual(results[0]["verdict"], "wrong_answer")

    def test_32_php_runtime_error(self):
        code = """<?php throw new Exception("PHP error");"""
        res = execute(language="php", code=code)
        self.assertEqual(res.verdict, "runtime_error")

    def test_33_php_timeout(self):
        code = """<?php while(true) {}"""
        res = execute(language="php", code=code, time_limit_ms=1000)
        self.assertEqual(res.verdict, "tle")

    # ── SQL / MYSQL JUDGE TESTS ──────────────────────────────────────────────

    def test_34_sql_valid_query(self):
        schema = "CREATE TABLE users (id INT PRIMARY KEY, name TEXT, role TEXT);"
        seed = "INSERT INTO users VALUES (1, 'Alice', 'admin'), (2, 'Bob', 'student');"
        query = "SELECT name FROM users WHERE role = 'admin';"
        res = execute_sql(
            query=query,
            schema_sql=schema,
            seed_data_sql=seed,
            expected_output="Alice",
        )
        self.assertEqual(res.verdict, "accepted")
        self.assertTrue(res.output_matched)

    def test_35_sql_wrong_answer(self):
        schema = "CREATE TABLE users (id INT PRIMARY KEY, name TEXT, role TEXT);"
        seed = "INSERT INTO users VALUES (1, 'Alice', 'admin'), (2, 'Bob', 'student');"
        query = "SELECT name FROM users WHERE role = 'student';"
        res = execute_sql(
            query=query,
            schema_sql=schema,
            seed_data_sql=seed,
            expected_output="Alice",
        )
        self.assertEqual(res.verdict, "wrong_answer")
        self.assertFalse(res.output_matched)

    def test_36_sql_syntax_error(self):
        query = "SELEEEECT * FORM nowhere;"
        res = execute_sql(query=query)
        self.assertEqual(res.verdict, "runtime_error")
        self.assertIn("syntax", res.stderr.lower())

    def test_37_sql_forbidden_operations(self):
        prohibited = [
            "DROP TABLE users;",
            "ALTER TABLE users ADD COLUMN age INT;",
            "CREATE USER 'attacker'@'%' IDENTIFIED BY 'pass';",
            "GRANT ALL PRIVILEGES ON *.* TO 'attacker'@'%';",
            "REVOKE ALL ON users FROM 'student';",
            "SELECT LOAD_FILE('/etc/passwd');",
            "SELECT * INTO OUTFILE '/tmp/hack.txt' FROM users;",
        ]
        for query in prohibited:
            err = validate_sql_query(query)
            self.assertIsNotNone(err, f"Query '{query}' was not blocked by SQL validator!")

            res = execute_sql(query=query)
            self.assertEqual(res.verdict, "wrong_answer")
            self.assertIn("Security restriction", res.stderr)

    def test_38_sql_isolation_between_submissions(self):
        """Tables and data created in one submission must not bleed into another."""
        schema = "CREATE TABLE secret_submission1 (val INT);"
        seed = "INSERT INTO secret_submission1 VALUES (999);"
        query1 = "SELECT val FROM secret_submission1;"
        res1 = execute_sql(query=query1, schema_sql=schema, seed_data_sql=seed)
        self.assertEqual(res1.verdict, "accepted")

        # Second submission executes on a fresh isolated DB without secret_submission1
        query2 = "SELECT val FROM secret_submission1;"
        res2 = execute_sql(query=query2)
        self.assertEqual(res2.verdict, "runtime_error")
        self.assertTrue("no such table" in res2.stderr.lower() or "doesn't exist" in res2.stderr.lower())

    def test_39_sql_timeout(self):
        """Expensive query exceeding time limit must time out."""
        query = "SELECT SLEEP(2);"
        res = execute_sql(query=query, time_limit_ms=500)
        self.assertEqual(res.verdict, "tle")

    # ── DJANGO APPLICATION JUDGE TESTS ───────────────────────────────────────

    def test_40_django_valid_application(self):
        student_views = """from django.http import JsonResponse
def ping(request):
    return JsonResponse({'status': 'ok', 'score': 100})
urlpatterns = [
    from django.urls import path
    path('ping/', ping),
]"""
        # Cleaner student code:
        student_views = """from django.http import JsonResponse
from django.urls import path

def ping(request):
    return JsonResponse({'status': 'ok'})

urlpatterns = [
    path('ping/', ping),
]"""
        test_code = """from django.test import TestCase, Client
class AppTests(TestCase):
    def test_ping(self):
        client = Client()
        res = client.get('/ping/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), {'status': 'ok'})
"""
        res = execute_django(student_code=student_views, test_code=test_code)
        self.assertEqual(res.verdict, "accepted")
        self.assertTrue(res.output_matched)

    def test_41_django_failing_test(self):
        student_views = """from django.http import JsonResponse
from django.urls import path

def ping(request):
    return JsonResponse({'status': 'wrong'})

urlpatterns = [
    path('ping/', ping),
]"""
        test_code = """from django.test import TestCase, Client
class AppTests(TestCase):
    def test_ping(self):
        client = Client()
        res = client.get('/ping/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), {'status': 'ok'})
"""
        res = execute_django(student_code=student_views, test_code=test_code)
        self.assertEqual(res.verdict, "wrong_answer")
        self.assertFalse(res.output_matched)

    def test_42_django_syntax_compilation_error(self):
        student_views = """def broken_syntax(request:
    return JsonResponse()"""
        test_code = """from django.test import TestCase
class AppTests(TestCase):
    def test_dummy(self):
        pass
"""
        res = execute_django(student_code=student_views, test_code=test_code)
        self.assertEqual(res.verdict, "compilation_error")
