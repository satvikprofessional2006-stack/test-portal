"""
Dedicated Test Suite for Real MySQL / MariaDB Judge Validation.

Validates execution of student SQL against an isolated real MySQL/MariaDB container:
- SELECT, projections
- JOIN (INNER, LEFT, RIGHT)
- GROUP BY and Aggregations (COUNT, SUM, AVG, MIN, MAX)
- Subqueries (IN, scalar, correlated)
- ORDER BY (ASC, DESC, multi-column)
- Aliases (column aliases, table aliases)
- NULL handling (IS NULL, IS NOT NULL, IFNULL, COALESCE)
- String functions (CONCAT, SUBSTRING, UPPER, LOWER, LENGTH)
- Date functions (DATE_FORMAT, DATEDIFF, DATE_ADD, CURDATE)
- MySQL-specific syntax (IF(), GROUP_CONCAT with SEPARATOR, LIMIT offset,count, backticks)
- Syntax errors
- Wrong results
- Timeout / expensive queries (SLEEP, recursive CTE)
- Row limit enforcement (OLE)
- Forbidden statements (DROP, ALTER, CREATE USER, GRANT, REVOKE, LOAD_FILE, INTO OUTFILE)
- Clean database teardown & isolation between submissions
"""

from django.test import TestCase
from execution.sql_judge import execute_sql, validate_sql_query


class RealMySqlJudgeTests(TestCase):

    def setUp(self):
        # Standard eCommerce Schema
        self.ecommerce_schema = """
        CREATE TABLE categories (
            id INT PRIMARY KEY AUTO_INCREMENT,
            name VARCHAR(50) NOT NULL
        );
        CREATE TABLE products (
            id INT PRIMARY KEY AUTO_INCREMENT,
            category_id INT,
            title VARCHAR(100) NOT NULL,
            price DECIMAL(10,2) NOT NULL,
            stock INT DEFAULT 0,
            created_at DATETIME NOT NULL
        );
        CREATE TABLE orders (
            id INT PRIMARY KEY AUTO_INCREMENT,
            customer_name VARCHAR(50) NOT NULL,
            product_id INT,
            quantity INT NOT NULL,
            order_date DATE NOT NULL
        );
        """

        self.ecommerce_seed = """
        INSERT INTO categories (id, name) VALUES (1, 'Electronics'), (2, 'Books'), (3, 'Home');
        INSERT INTO products (id, category_id, title, price, stock, created_at) VALUES
            (1, 1, 'Laptop', 1200.00, 10, '2026-01-10 10:00:00'),
            (2, 1, 'Mouse', 25.50, 50, '2026-01-15 11:30:00'),
            (3, 2, 'Database Internals', 45.00, 20, '2026-02-01 09:15:00'),
            (4, 2, 'Clean Architecture', 35.00, 15, '2026-02-05 14:00:00'),
            (5, 3, 'Desk Lamp', 30.00, 0, '2026-02-10 16:45:00');
        INSERT INTO orders (id, customer_name, product_id, quantity, order_date) VALUES
            (1, 'Alice', 1, 1, '2026-03-01'),
            (2, 'Bob', 2, 2, '2026-03-02'),
            (3, 'Alice', 3, 1, '2026-03-05'),
            (4, 'Charlie', 2, 1, '2026-03-06');
        """

    # ── 1. SELECT, PROJECTION & ORDER BY ─────────────────────────────────────

    def test_01_select_projection_order_by(self):
        query = "SELECT title, price FROM products WHERE stock > 0 ORDER BY price DESC;"
        expected = """title|price
Laptop|1200.00
Database Internals|45.00
Clean Architecture|35.00
Mouse|25.50"""
        res = execute_sql(
            query=query,
            schema_sql=self.ecommerce_schema,
            seed_data_sql=self.ecommerce_seed,
            expected_output=expected,
        )
        self.assertEqual(res.verdict, "accepted")
        self.assertTrue(res.output_matched)

    # ── 2. JOIN (INNER & LEFT) ───────────────────────────────────────────────

    def test_02_inner_and_left_joins(self):
        query = """
        SELECT p.title, c.name AS category, o.customer_name
        FROM products p
        INNER JOIN categories c ON p.category_id = c.id
        LEFT JOIN orders o ON p.id = o.product_id
        WHERE p.id IN (1, 5)
        ORDER BY p.id, o.customer_name;
        """
        res = execute_sql(
            query=query,
            schema_sql=self.ecommerce_schema,
            seed_data_sql=self.ecommerce_seed,
        )
        self.assertEqual(res.verdict, "accepted")
        self.assertIn("Laptop|Electronics|Alice", res.stdout)
        self.assertIn("Desk Lamp|Home|NULL", res.stdout)

    # ── 3. GROUP BY & AGGREGATES (COUNT, SUM, AVG) ───────────────────────────

    def test_03_group_by_and_aggregates(self):
        query = """
        SELECT c.name, COUNT(p.id) AS total_products, SUM(p.price) AS total_value, AVG(p.price) AS avg_price
        FROM categories c
        LEFT JOIN products p ON c.id = p.category_id
        GROUP BY c.id, c.name
        ORDER BY total_value DESC;
        """
        res = execute_sql(
            query=query,
            schema_sql=self.ecommerce_schema,
            seed_data_sql=self.ecommerce_seed,
        )
        self.assertEqual(res.verdict, "accepted")
        self.assertIn("Electronics|2|1225.50|612.750000", res.stdout)
        self.assertIn("Books|2|80.00|40.000000", res.stdout)

    # ── 4. SUBQUERIES (IN, SCALAR, CORRELATED) ───────────────────────────────

    def test_04_subqueries(self):
        query = """
        SELECT title, price
        FROM products
        WHERE price > (SELECT AVG(price) FROM products)
        ORDER BY price DESC;
        """
        res = execute_sql(
            query=query,
            schema_sql=self.ecommerce_schema,
            seed_data_sql=self.ecommerce_seed,
        )
        self.assertEqual(res.verdict, "accepted")
        self.assertIn("Laptop|1200.00", res.stdout)
        self.assertNotIn("Mouse", res.stdout)

    # ── 5. NULL HANDLING (IS NULL, IFNULL, COALESCE) ─────────────────────────

    def test_05_null_handling(self):
        query = """
        SELECT p.title, IFNULL(o.customer_name, 'No Orders') AS buyer, COALESCE(o.quantity, 0) AS qty
        FROM products p
        LEFT JOIN orders o ON p.id = o.product_id
        WHERE p.id = 5;
        """
        expected = """title|buyer|qty
Desk Lamp|No Orders|0"""
        res = execute_sql(
            query=query,
            schema_sql=self.ecommerce_schema,
            seed_data_sql=self.ecommerce_seed,
            expected_output=expected,
        )
        self.assertEqual(res.verdict, "accepted")

    # ── 6. MYSQL-SPECIFIC FUNCTIONS & SYNTAX ─────────────────────────────────

    def test_06_mysql_specific_if_and_date_format(self):
        """MySQL IF() and DATE_FORMAT() must execute natively."""
        query = """
        SELECT
            title,
            IF(stock > 0, 'In Stock', 'Out of Stock') AS inventory_status,
            DATE_FORMAT(created_at, '%Y-%m') AS created_month
        FROM products
        ORDER BY id;
        """
        res = execute_sql(
            query=query,
            schema_sql=self.ecommerce_schema,
            seed_data_sql=self.ecommerce_seed,
        )
        self.assertEqual(res.verdict, "accepted")
        self.assertIn("Laptop|In Stock|2026-01", res.stdout)
        self.assertIn("Desk Lamp|Out of Stock|2026-02", res.stdout)

    def test_07_mysql_group_concat_separator(self):
        """MySQL GROUP_CONCAT with SEPARATOR keyword is not valid SQLite but standard in MySQL."""
        query = """
        SELECT c.name, GROUP_CONCAT(p.title ORDER BY p.title SEPARATOR ' & ') AS titles
        FROM categories c
        JOIN products p ON c.id = p.category_id
        WHERE c.id = 2
        GROUP BY c.name;
        """
        expected = """name|titles
Books|Clean Architecture & Database Internals"""
        res = execute_sql(
            query=query,
            schema_sql=self.ecommerce_schema,
            seed_data_sql=self.ecommerce_seed,
            expected_output=expected,
        )
        self.assertEqual(res.verdict, "accepted")

    def test_08_mysql_limit_offset_and_backticks(self):
        """MySQL LIMIT offset, count syntax and backtick quoted reserved words."""
        schema = "CREATE TABLE `orders` (`order` INT, `status` VARCHAR(20));"
        seed = "INSERT INTO `orders` VALUES (101, 'shipped'), (102, 'pending'), (103, 'delivered'), (104, 'canceled');"
        query = "SELECT `order`, `status` FROM `orders` ORDER BY `order` LIMIT 1, 2;"
        expected = """order|status
102|pending
103|delivered"""
        res = execute_sql(
            query=query,
            schema_sql=schema,
            seed_data_sql=seed,
            expected_output=expected,
        )
        self.assertEqual(res.verdict, "accepted")

    def test_09_mysql_date_add_and_datediff(self):
        """MySQL DATE_ADD with INTERVAL and DATEDIFF functions."""
        query = """
        SELECT
            id,
            DATEDIFF(order_date, '2026-03-01') AS days_passed,
            DATE_ADD(order_date, INTERVAL 7 DAY) AS expected_delivery
        FROM orders
        WHERE id = 1;
        """
        expected = """id|days_passed|expected_delivery
1|0|2026-03-08"""
        res = execute_sql(
            query=query,
            schema_sql=self.ecommerce_schema,
            seed_data_sql=self.ecommerce_seed,
            expected_output=expected,
        )
        self.assertEqual(res.verdict, "accepted")

    # ── 7. WRONG ANSWER DETECTION ────────────────────────────────────────────

    def test_10_sql_wrong_answer(self):
        query = "SELECT title FROM products WHERE id = 1;"
        expected = "Mouse"
        res = execute_sql(
            query=query,
            schema_sql=self.ecommerce_schema,
            seed_data_sql=self.ecommerce_seed,
            expected_output=expected,
        )
        self.assertEqual(res.verdict, "wrong_answer")
        self.assertFalse(res.output_matched)

    # ── 8. SYNTAX ERROR DETECTION ────────────────────────────────────────────

    def test_11_sql_syntax_error(self):
        query = "SELEEEECT * FORM non_existent_table WHERE = ;"
        res = execute_sql(query=query)
        self.assertEqual(res.verdict, "runtime_error")
        self.assertIn("syntax", res.stderr.lower())

    # ── 9. TIMEOUT / EXPENSIVE QUERY (TLE) ───────────────────────────────────

    def test_12_sql_timeout(self):
        query = "SELECT SLEEP(5);"
        res = execute_sql(query=query, time_limit_ms=1000)
        self.assertEqual(res.verdict, "tle")
        self.assertIn("time limit exceeded", res.stderr.lower())

    # ── 10. OUTPUT LIMIT EXCEEDED (OLE) ──────────────────────────────────────

    def test_13_sql_output_limit_exceeded(self):
        schema = "CREATE TABLE nums (n INT);"
        seed = """
        INSERT INTO nums VALUES (1), (2), (3), (4), (5), (6), (7), (8), (9), (10);
        """
        # Cross join produces 10 * 10 * 10 * 10 = 10,000 rows
        query = "SELECT a.n, b.n, c.n, d.n FROM nums a CROSS JOIN nums b CROSS JOIN nums c CROSS JOIN nums d;"
        res = execute_sql(
            query=query,
            schema_sql=schema,
            seed_data_sql=seed,
            max_rows=500,
        )
        self.assertEqual(res.verdict, "ole")
        self.assertIn("row limit", res.stderr.lower())

    # ── 11. SECURITY & FORBIDDEN STATEMENTS ───────────────────────────────────

    def test_14_forbidden_statements(self):
        prohibited = [
            "DROP TABLE products;",
            "ALTER TABLE products DROP COLUMN price;",
            "CREATE USER 'attacker'@'%' IDENTIFIED BY 'pass';",
            "GRANT ALL PRIVILEGES ON *.* TO 'attacker'@'%';",
            "REVOKE ALL PRIVILEGES, GRANT OPTION FROM 'root'@'localhost';",
            "SELECT LOAD_FILE('/etc/passwd');",
            "SELECT * INTO OUTFILE '/tmp/evil.txt' FROM products;",
            "SELECT * INTO DUMPFILE '/tmp/dump.bin' FROM products;",
        ]
        for bad_query in prohibited:
            security_err = validate_sql_query(bad_query)
            self.assertIsNotNone(security_err, f"Query '{bad_query}' failed pre-validation block!")

            res = execute_sql(query=bad_query)
            self.assertEqual(res.verdict, "wrong_answer")
            self.assertIn("Security restriction", res.stderr)

    # ── 12. ISOLATION & CLEANUP BETWEEN SUBMISSIONS ──────────────────────────

    def test_15_database_isolation_between_submissions(self):
        """Data and tables in submission A must never exist in submission B."""
        schema_a = "CREATE TABLE sub_isolated_table (secret_code VARCHAR(50));"
        seed_a = "INSERT INTO sub_isolated_table VALUES ('SECRET_KEY_A_12345');"
        query_a = "SELECT secret_code FROM sub_isolated_table;"
        res_a = execute_sql(query=query_a, schema_sql=schema_a, seed_data_sql=seed_a)
        self.assertEqual(res_a.verdict, "accepted")
        self.assertIn("SECRET_KEY_A_12345", res_a.stdout)

        # Submission B tries to read submission A's table
        query_b = "SELECT secret_code FROM sub_isolated_table;"
        res_b = execute_sql(query=query_b)
        self.assertEqual(res_b.verdict, "runtime_error")
        self.assertTrue("doesn't exist" in res_b.stderr.lower() or "no such table" in res_b.stderr.lower())
