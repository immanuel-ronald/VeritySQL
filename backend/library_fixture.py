"""Small, independent cross-schema evaluation for local paired runs."""
from sqlalchemy import create_engine

from catalog import discover
from main import engine
from execution import run
from store import connect

DDL = """
REVOKE CREATE, TEMPORARY ON DATABASE verity_library FROM PUBLIC;
CREATE SCHEMA analytics;
SET search_path TO analytics;
CREATE TABLE authors(id int PRIMARY KEY, name text);
CREATE TABLE books(id int PRIMARY KEY, title text, author_id int REFERENCES authors, published int);
CREATE TABLE branches(id int PRIMARY KEY, name text);
CREATE TABLE members(id int PRIMARY KEY, name text, branch_id int REFERENCES branches);
CREATE TABLE copies(id int PRIMARY KEY, book_id int REFERENCES books, branch_id int REFERENCES branches);
CREATE TABLE loans(id int PRIMARY KEY, copy_id int REFERENCES copies, member_id int REFERENCES members, returned date);
CREATE TABLE events(id int PRIMARY KEY, branch_id int REFERENCES branches, attendees int);
CREATE TABLE holds(id int PRIMARY KEY, book_id int REFERENCES books, member_id int REFERENCES members);
INSERT INTO authors VALUES (1,'Jay'),(2,'Sam'),(3,'Kim');
INSERT INTO books VALUES (1,'Dawn',2,2019),(2,'Tides',1,2021),(3,'Orbit',2,2022),(4,'Light',3,2021);
INSERT INTO branches VALUES (1,'East'),(2,'West');
INSERT INTO members VALUES (1,'Flo',2),(2,'Lou',1),(3,'Kay',1);
INSERT INTO copies VALUES (1,3,1),(2,2,1),(3,1,2),(4,3,2),(5,4,1);
INSERT INTO loans VALUES (1,1,1,null),(2,3,1,'2025-01-01'),(3,3,3,null),(4,4,2,'2025-01-07');
INSERT INTO events VALUES (1,1,11),(2,1,10),(3,2,17);
INSERT INTO holds VALUES (1,1,3),(2,1,1),(3,3,1);
GRANT USAGE ON SCHEMA analytics TO verity_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA analytics TO verity_reader;
"""

QUESTIONS = [
    ("How many books were published after 2020?", [[3]]),
    ("List book titles published in 2021 alphabetically.", [["Light"], ["Tides"]]),
    ("How many loans have no return date?", [[2]]),
    ("What is the total attendance across all events?", [[38]]),
    ("Which book titles did Sam write? Sort alphabetically.", [["Dawn"], ["Orbit"]]),
    ("List the names of East branch members alphabetically.", [["Kay"], ["Lou"]]),
    ("How many copies of Orbit are there?", [[2]]),
    ("List branch names and total event attendance per branch in descending attendance order.",
     [["East", 21], ["West", 17]]),
    ("Which members have never placed a hold? Return names alphabetically.", [["Lou"]]),
    ("Which book titles have never been loaned? Sort alphabetically.", [["Light"], ["Tides"]]),
    ("How many distinct members borrowed books written by Sam?", [[3]]),
    ("List the titles that Flo has on hold in alphabetical order.", [["Dawn"], ["Orbit"]]),
]


# Independent reference checks keep stale local fixtures from silently changing scores.
CHECKS = [
    "SELECT count(*) FROM books WHERE published > 2020",
    "SELECT title FROM books WHERE published=2021 ORDER BY title",
    "SELECT count(*) FROM loans WHERE returned IS NULL",
    "SELECT sum(attendees) FROM events",
    "SELECT title FROM books b JOIN authors a ON b.author_id=a.id WHERE a.name='Sam' ORDER BY title",
    "SELECT m.name FROM members m JOIN branches b ON m.branch_id=b.id WHERE b.name='East' ORDER BY m.name",
    "SELECT count(*) FROM copies c JOIN books b ON c.book_id=b.id WHERE title='Orbit'",
    "SELECT b.name, sum(attendees) FROM events e JOIN branches b ON e.branch_id=b.id GROUP BY b.name ORDER BY sum(attendees) DESC",
    "SELECT name FROM members WHERE id NOT IN (SELECT member_id FROM holds) ORDER BY name",
    "SELECT title FROM books WHERE id NOT IN (SELECT book_id FROM copies c JOIN loans l ON l.copy_id=c.id) ORDER BY title",
    "SELECT count(DISTINCT l.member_id) FROM loans l JOIN copies c ON c.id=l.copy_id JOIN books b ON b.id=c.book_id JOIN authors a ON a.id=b.author_id WHERE a.name='Sam'",
    "SELECT title FROM books b JOIN holds h ON b.id=h.book_id JOIN members m ON h.member_id=m.id WHERE m.name='Flo' ORDER BY title",
]


def fixture():
    with connect(True, database="postgres") as admin:
        if not admin.execute("SELECT 1 FROM pg_database WHERE datname='verity_library'").fetchone():
            admin.execute("CREATE DATABASE verity_library")
            with connect(True, database="verity_library") as db:
                db.execute(DDL)
    reader = create_engine(engine.url.set(database="verity_library"))
    cases = [dict(id=f"library{i}", question=q, action="query")
             for i, (q, _) in enumerate(QUESTIONS, 1)]
    catalog = discover(reader)
    for sql, (question, expected) in zip(CHECKS, QUESTIONS, strict=True):
        report = run(reader, catalog, sql, execute=True, question=question)
        if report.get("rows") != expected:
            raise ValueError(f"Library reference failed for {question}")
    return reader, catalog, cases, {c["id"]: a for c, (_, a) in zip(cases, QUESTIONS)}
