import os, uuid, re, time, json, sqlite3
from datetime import datetime
from pymongo import MongoClient
from dotenv import load_dotenv

load_dotenv()

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
_is_local_mongo = ("localhost" in MONGO_URI or "127.0.0.1" in MONGO_URI)
_mongo_timeout_ms = 400 if _is_local_mongo else 2500
_mongo_socket_ms = 400 if _is_local_mongo else 5000
client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=_mongo_timeout_ms, connectTimeoutMS=_mongo_timeout_ms, socketTimeoutMS=_mongo_socket_ms)
raw_db = client["doubt_solver_db"]

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "doubt_solver.db")

def get_sqlite_conn():
    conn = sqlite3.connect(DB_PATH, timeout=10.0, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn

_mongo_ok = None
_last_check = 0

def is_mongo_alive():
    global _mongo_ok, _last_check
    now = time.time()
    if _mongo_ok is not None and (now - _last_check < 300):
        return _mongo_ok
    if "localhost" in MONGO_URI or "127.0.0.1" in MONGO_URI:
        import socket
        try:
            s = socket.create_connection(("127.0.0.1", 27017), timeout=0.05)
            s.close()
        except Exception:
            _mongo_ok = False
            _last_check = now
            return False
    try:
        client.admin.command("ping")
        _mongo_ok = True
    except Exception:
        _mongo_ok = False
    _last_check = now
    return _mongo_ok

class InsertResult:
    def __init__(self, inserted_id):
        self.inserted_id = inserted_id

class UpdateResult:
    def __init__(self, matched_count, modified_count):
        self.matched_count = matched_count
        self.modified_count = modified_count

class DeleteResult:
    def __init__(self, deleted_count):
        self.deleted_count = deleted_count

class MockCursor:
    def __init__(self, docs):
        self.docs = list(docs)

    def sort(self, key_or_list, direction=1):
        if isinstance(key_or_list, list):
            for k, d in reversed(key_or_list):
                self.docs.sort(key=lambda x: str(self._get_val(x, k) or ""), reverse=(d == -1))
        else:
            self.docs.sort(key=lambda x: str(self._get_val(x, key_or_list) or ""), reverse=(direction == -1))
        return self

    def limit(self, n):
        self.docs = self.docs[:n]
        return self

    def _get_val(self, doc, path):
        parts = path.split(".")
        curr = doc
        for p in parts:
            if isinstance(curr, dict):
                curr = curr.get(p)
            else:
                return None
        return curr

    def __iter__(self):
        return iter(self.docs)

    def __len__(self):
        return len(self.docs)

    def __getitem__(self, index):
        return self.docs[index]

class SafeCollection:
    def __init__(self, raw_col, seed_docs=None):
        self.raw_col = raw_col
        self.table_name = f"col_{raw_col.name}"
        self._init_table(seed_docs)

    def _init_table(self, seed_docs):
        conn = get_sqlite_conn()
        try:
            conn.execute(f"CREATE TABLE IF NOT EXISTS {self.table_name} (id TEXT PRIMARY KEY, data TEXT)")
            cur = conn.execute(f"SELECT COUNT(*) FROM {self.table_name}")
            count = cur.fetchone()[0]
            if count == 0 and seed_docs:
                for d in seed_docs:
                    doc_copy = dict(d)
                    if "id" not in doc_copy:
                        doc_copy["id"] = str(uuid.uuid4().hex[:8])
                    conn.execute(
                        f"INSERT OR REPLACE INTO {self.table_name} (id, data) VALUES (?, ?)",
                        (str(doc_copy["id"]), json.dumps(doc_copy, default=str))
                    )
                conn.commit()
        finally:
            conn.close()

    def pull_from_mongo(self):
        if not is_mongo_alive():
            return
        try:
            docs = list(self.raw_col.find({}))
            if not docs:
                return
            conn = get_sqlite_conn()
            try:
                for d in docs:
                    doc_copy = dict(d)
                    if "_id" in doc_copy:
                        if "id" not in doc_copy:
                            doc_copy["id"] = str(doc_copy["_id"])
                        doc_copy.pop("_id", None)
                    if "id" not in doc_copy:
                        doc_copy["id"] = f"id-{uuid.uuid4().hex[:8]}"
                    conn.execute(
                        f"INSERT OR REPLACE INTO {self.table_name} (id, data) VALUES (?, ?)",
                        (str(doc_copy["id"]), json.dumps(doc_copy, default=str))
                    )
                conn.commit()
            finally:
                conn.close()
        except Exception:
            pass

    def _get_val(self, doc, path):
        parts = path.split(".")
        curr = doc
        for p in parts:
            if isinstance(curr, dict):
                curr = curr.get(p)
            else:
                return None
        return curr

    def _matches(self, doc, query):
        if not query:
            return True
        for k, v in query.items():
            if k == "$or":
                if not any(self._matches(doc, cond) for cond in v):
                    return False
                continue
            if k == "$and":
                if not all(self._matches(doc, cond) for cond in v):
                    return False
                continue

            doc_val = self._get_val(doc, k)
            if isinstance(v, dict):
                for op, op_val in v.items():
                    if op == "$ne":
                        if doc_val == op_val:
                            return False
                    elif op == "$exists":
                        has_key = self._get_val(doc, k) is not None
                        if has_key != op_val:
                            return False
                    elif op == "$gte":
                        if doc_val is None or doc_val < op_val:
                            return False
                    elif op == "$regex":
                        flags = re.IGNORECASE if "i" in v.get("$options", "") else 0
                        if not re.search(op_val, str(doc_val or ""), flags):
                            return False
            else:
                if k == "id" or k == "_id":
                    id_match = (str(doc.get("id")) == str(v)) or (str(doc.get("_id", "")) == str(v))
                    if not id_match:
                        return False
                elif str(doc_val) != str(v) and doc_val != v:
                    return False
        return True

    def find(self, query=None, projection=None):
        query = query or {}
        matched = []
        conn = get_sqlite_conn()
        try:
            cur = conn.execute(f"SELECT data FROM {self.table_name}")
            rows = cur.fetchall()
            for row in rows:
                try:
                    d = json.loads(row[0])
                except Exception:
                    continue
                if self._matches(d, query):
                    if projection and isinstance(projection, dict):
                        for pk, pv in projection.items():
                            if pv == 0:
                                d.pop(pk, None)
                    matched.append(d)
        finally:
            conn.close()
        return MockCursor(matched)

    def find_one(self, query=None, projection=None):
        query = query or {}
        conn = get_sqlite_conn()
        try:
            cur = conn.execute(f"SELECT data FROM {self.table_name}")
            rows = cur.fetchall()
            for row in rows:
                try:
                    d = json.loads(row[0])
                except Exception:
                    continue
                if self._matches(d, query):
                    if projection and isinstance(projection, dict):
                        for pk, pv in projection.items():
                            if pv == 0:
                                d.pop(pk, None)
                    return d
        finally:
            conn.close()
        return None

    def count_documents(self, query=None):
        query = query or {}
        if not query:
            conn = get_sqlite_conn()
            try:
                cur = conn.execute(f"SELECT COUNT(*) FROM {self.table_name}")
                return cur.fetchone()[0]
            finally:
                conn.close()
        matched_count = 0
        conn = get_sqlite_conn()
        try:
            cur = conn.execute(f"SELECT data FROM {self.table_name}")
            rows = cur.fetchall()
            for row in rows:
                try:
                    d = json.loads(row[0])
                except Exception:
                    continue
                if self._matches(d, query):
                    matched_count += 1
        finally:
            conn.close()
        return matched_count

    def insert_one(self, doc):
        d = dict(doc)
        if "id" not in d:
            d["id"] = f"id-{uuid.uuid4().hex[:8]}"
        conn = get_sqlite_conn()
        try:
            conn.execute(
                f"INSERT OR REPLACE INTO {self.table_name} (id, data) VALUES (?, ?)",
                (str(d["id"]), json.dumps(d, default=str))
            )
            conn.commit()
        finally:
            conn.close()
        if is_mongo_alive():
            try:
                return self.raw_col.insert_one(dict(d))
            except Exception:
                pass
        return InsertResult(d["id"])

    def insert_many(self, doc_list):
        for doc in doc_list:
            self.insert_one(doc)

    def update_one(self, query, update, upsert=False, **kwargs):
        matched = False
        conn = get_sqlite_conn()
        try:
            cur = conn.execute(f"SELECT id, data FROM {self.table_name}")
            rows = cur.fetchall()
            for row in rows:
                doc_id = row[0]
                try:
                    d = json.loads(row[1])
                except Exception:
                    continue
                if self._matches(d, query):
                    matched = True
                    if "$set" in update:
                        for k, v in update["$set"].items():
                            parts = k.split(".")
                            curr = d
                            for p in parts[:-1]:
                                curr = curr.setdefault(p, {})
                            curr[parts[-1]] = v
                    if "$push" in update:
                        for k, v in update["$push"].items():
                            arr = d.setdefault(k, [])
                            if isinstance(arr, list):
                                if isinstance(v, dict) and "$each" in v:
                                    arr.extend(v["$each"])
                                else:
                                    arr.append(v)
                    conn.execute(
                        f"UPDATE {self.table_name} SET data = ? WHERE id = ?",
                        (json.dumps(d, default=str), str(doc_id))
                    )
                    conn.commit()
                    break
            if not matched and upsert:
                new_doc = dict(query)
                if "$set" in update:
                    new_doc.update(update["$set"])
                if "id" not in new_doc:
                    new_doc["id"] = f"id-{uuid.uuid4().hex[:8]}"
                conn.execute(
                    f"INSERT OR REPLACE INTO {self.table_name} (id, data) VALUES (?, ?)",
                    (str(new_doc["id"]), json.dumps(new_doc, default=str))
                )
                conn.commit()
                matched = True
        finally:
            conn.close()
        if is_mongo_alive():
            try:
                return self.raw_col.update_one(query, update, upsert=upsert, **kwargs)
            except Exception:
                pass
        return UpdateResult(1 if matched else 0, 1 if matched else 0)

    def update_many(self, query, update, upsert=False, **kwargs):
        mod_count = 0
        conn = get_sqlite_conn()
        try:
            cur = conn.execute(f"SELECT id, data FROM {self.table_name}")
            rows = cur.fetchall()
            for row in rows:
                doc_id = row[0]
                try:
                    d = json.loads(row[1])
                except Exception:
                    continue
                if self._matches(d, query):
                    if "$set" in update:
                        for k, v in update["$set"].items():
                            parts = k.split(".")
                            curr = d
                            for p in parts[:-1]:
                                curr = curr.setdefault(p, {})
                            curr[parts[-1]] = v
                    conn.execute(
                        f"UPDATE {self.table_name} SET data = ? WHERE id = ?",
                        (json.dumps(d, default=str), str(doc_id))
                    )
                    mod_count += 1
            if mod_count > 0:
                conn.commit()
        finally:
            conn.close()
        if is_mongo_alive():
            try:
                return self.raw_col.update_many(query, update, upsert=upsert, **kwargs)
            except Exception:
                pass
        return UpdateResult(mod_count, mod_count)

    def delete_one(self, query):
        del_count = 0
        conn = get_sqlite_conn()
        try:
            cur = conn.execute(f"SELECT id, data FROM {self.table_name}")
            rows = cur.fetchall()
            for row in rows:
                doc_id = row[0]
                try:
                    d = json.loads(row[1])
                except Exception:
                    continue
                if self._matches(d, query):
                    conn.execute(f"DELETE FROM {self.table_name} WHERE id = ?", (str(doc_id),))
                    conn.commit()
                    del_count = 1
                    break
        finally:
            conn.close()
        if is_mongo_alive():
            try:
                return self.raw_col.delete_one(query)
            except Exception:
                pass
        return DeleteResult(del_count)

def clean_doc(doc):
    if doc is None:
        return None
    if isinstance(doc, MockCursor) or isinstance(doc, list):
        return [clean_doc(item) for item in doc]
    if isinstance(doc, dict):
        d = dict(doc)
        if "_id" in d:
            if "id" not in d:
                d["id"] = str(d["_id"])
            del d["_id"]
        return d
    return doc

initial_users = [
    {
        "id": "u-admin-1",
        "name": "System Administrator",
        "email": "admin@doubtsolver.com",
        "password": "AdminPass@123",
        "role": "admin",
        "created_at": datetime.utcnow().isoformat()
    },
    {
        "id": "u-teacher-1",
        "name": "Prof. Sarah Jenkins",
        "email": "teacher@doubtsolver.com",
        "password": "TeacherPass@123",
        "role": "teacher",
        "subject": "Mathematics",
        "created_at": datetime.utcnow().isoformat()
    },
    {
        "id": "u-student-1",
        "name": "Alex Rivera",
        "email": "student@doubtsolver.com",
        "password": "StudentPass@123",
        "role": "student",
        "grade": "12th Grade",
        "created_at": datetime.utcnow().isoformat()
    }
]

initial_subjects = [
    {"id": "sub-1", "name": "Mathematics", "icon": "calculator", "color": "blue", "description": "Calculus, Algebra, Geometry, Trigonometry"},
    {"id": "sub-2", "name": "Physics", "icon": "zap", "color": "amber", "description": "Mechanics, Thermodynamics, Electromagnetism"},
    {"id": "sub-3", "name": "Chemistry", "icon": "flask", "color": "emerald", "description": "Organic, Inorganic, Physical Chemistry"},
    {"id": "sub-4", "name": "Computer Science", "icon": "code", "color": "violet", "description": "Algorithms, Data Structures, Python, C++"},
    {"id": "sub-5", "name": "English", "icon": "book", "color": "rose", "description": "Grammar, Literature, Reading Comprehension"},
    {"id": "sub-6", "name": "Biology", "icon": "dna", "color": "teal", "description": "Genetics, Physiology, Cell Biology"}
]

initial_doubts = [
    {
        "id": "d-101",
        "user_id": "u-student-1",
        "user_name": "Alex Rivera",
        "title": "Evaluate the limit of (sin 3x) / x as x approaches 0",
        "question": "How do I evaluate the limit lim_{x -> 0} (sin 3x)/x without using L'Hopital's rule?",
        "subject": "Mathematics",
        "explanation_level": "intermediate",
        "type": "text",
        "status": "verified",
        "bookmarked": True,
        "solution": {
            "summary": "Use the fundamental trigonometric limit lim_{u -> 0} (sin u)/u = 1 by substituting u = 3x.",
            "steps": [
                {
                    "step_number": 1,
                    "title": "Recall Fundamental Limit Formula",
                    "content": "Recall the fundamental calculus limit: \\lim_{u \\to 0} \\frac{\\sin u}{u} = 1."
                },
                {
                    "step_number": 2,
                    "title": "Multiply and Balance Coefficients",
                    "content": "Multiply both the numerator and denominator by 3 so the denominator matches the inner angle 3x:\n$$\\lim_{x \\to 0} \\frac{\\sin(3x)}{x} = \\lim_{x \\to 0} 3 \\cdot \\frac{\\sin(3x)}{3x}$$"
                },
                {
                    "step_number": 3,
                    "title": "Evaluate with Substitution",
                    "content": "Let $u = 3x$. As $x \\to 0$, $u \\to 0$. We obtain:\n$$3 \\cdot \\lim_{u \\to 0} \\frac{\\sin u}{u} = 3 \\cdot 1 = 3$$"
                }
            ],
            "final_answer": "The limit is 3.",
            "key_takeaway": "For any constant k, lim_{x -> 0} sin(kx)/x = k."
        },
        "follow_ups": [
            {
                "id": "f-1",
                "sender": "student",
                "text": "What happens if the denominator is x squared instead?",
                "timestamp": datetime.utcnow().isoformat()
            },
            {
                "id": "f-2",
                "sender": "ai",
                "text": "If the expression is (sin 3x)/x^2, it decomposes to [(sin 3x)/x] * [1/x] -> 3 * (1/x). Since 1/x diverges to infinity from the right and negative infinity from the left, the two-sided limit does not exist.",
                "timestamp": datetime.utcnow().isoformat()
            }
        ],
        "feedback": {
            "rating": 5,
            "comment": "Very clear and easy to follow!",
            "helpful": True,
            "report_issue": False
        },
        "teacher_review": {
            "reviewed": True,
            "teacher_name": "Prof. Sarah Jenkins",
            "note": "Verified by instructor. Substitution is the standard recommended exam method."
        },
        "created_at": datetime.utcnow().isoformat()
    },
    {
        "id": "d-102",
        "user_id": "u-student-1",
        "user_name": "Alex Rivera",
        "title": "Binary search infinite loop error in Python",
        "question": "My binary search function gets stuck in an infinite loop when the target does not exist. Where is the bug?",
        "subject": "Computer Science",
        "explanation_level": "detailed",
        "type": "code",
        "code_snippet": "def binary_search(arr, target):\n    low = 0\n    high = len(arr)\n    while low <= high:\n        mid = (low + high) // 2\n        if arr[mid] == target:\n            return mid\n        elif arr[mid] < target:\n            low = mid\n        else:\n            high = mid\n    return -1",
        "code_language": "python",
        "status": "solved",
        "bookmarked": False,
        "solution": {
            "summary": "The pointers fail to strictly shrink the search range when low + 1 == high, and initial high should be len(arr) - 1.",
            "steps": [
                {
                    "step_number": 1,
                    "title": "Index Boundary Correction",
                    "content": "Initial high is len(arr). When low and high meet at index len(arr), arr[mid] raises an IndexError. Initialize high to len(arr) - 1."
                },
                {
                    "step_number": 2,
                    "title": "Eliminate Stagnant Pointers",
                    "content": "Setting low = mid or high = mid leads to an infinite cycle because integer division rounds down. Update low = mid + 1 and high = mid - 1."
                }
            ],
            "code_correction": "def binary_search(arr, target):\n    low = 0\n    high = len(arr) - 1\n    while low <= high:\n        mid = (low + high) // 2\n        if arr[mid] == target:\n            return mid\n        elif arr[mid] < target:\n            low = mid + 1\n        else:\n            high = mid - 1\n    return -1",
            "final_answer": "Use low = mid + 1 and high = mid - 1 with initial high = len(arr) - 1.",
            "key_takeaway": "Every iteration in binary search must guarantee a strict reduction of the active subarray interval."
        },
        "follow_ups": [],
        "feedback": {
            "rating": 5,
            "comment": "Fixed the issue immediately.",
            "helpful": True
        },
        "teacher_review": None,
        "created_at": datetime.utcnow().isoformat()
    }
]

initial_notifications = [
    {
        "id": "n-1",
        "user_id": "u-student-1",
        "title": "Teacher Solution Verified",
        "message": "Prof. Sarah Jenkins reviewed and approved your calculus limit doubt.",
        "read": False,
        "timestamp": datetime.utcnow().isoformat(),
        "link": "d-101"
    },
    {
        "id": "n-2",
        "user_id": "u-student-1",
        "title": "Practice Quiz Available",
        "message": "Take a 5-question quick quiz on limits to reinforce understanding.",
        "read": True,
        "timestamp": datetime.utcnow().isoformat(),
        "link": "quiz"
    }
]

initial_settings = [
    {
        "id": "global_settings",
        "grok_api_key": os.getenv("GROK_API_KEY", os.getenv("XAI_API_KEY", "")),
        "grok_model": "grok-2-latest",
        "system_prompt": "You are a world-class academic tutor. Deliver clear, verified, step-by-step explanations.",
        "default_explanation_level": "intermediate"
    }
]

initial_quizzes = [
    {
        "id": "quiz-init-1",
        "user_id": "u-student-1",
        "user_name": "Alex Rivera",
        "topic": "Work Energy Theorem",
        "subject": "Physics",
        "difficulty": "Medium",
        "question_count": 3,
        "questions": [
            {
                "id": 1,
                "question": "Which statement correctly represents the Work-Energy Theorem for a net external force acting on a point mass?",
                "options": [
                    "W_net = Delta K (Change in Kinetic Energy)",
                    "W_net = Delta U (Change in Potential Energy)",
                    "W_net = K_initial + K_final",
                    "W_net = 0 at all times"
                ],
                "correct_index": 0,
                "explanation": "The work-energy theorem states that net work done by all forces equals the change in the object's kinetic energy: W_net = Delta K."
            },
            {
                "id": 2,
                "question": "If the net work done on an object is positive, what happens to its kinetic energy?",
                "options": [
                    "Its kinetic energy decreases",
                    "Its kinetic energy increases",
                    "Its kinetic energy remains zero",
                    "Its speed drops to half"
                ],
                "correct_index": 1,
                "explanation": "Since W_net = K_f - K_i, positive net work implies K_f > K_i, meaning kinetic energy increases."
            },
            {
                "id": 3,
                "question": "A 2 kg mass accelerates from rest to 4 m/s. What is the total work done on the object?",
                "options": [
                    "8 Joules",
                    "16 Joules",
                    "32 Joules",
                    "4 Joules"
                ],
                "correct_index": 1,
                "explanation": "W_net = 1/2 m v_f^2 - 1/2 m v_i^2 = 1/2 * 2 * (4)^2 - 0 = 16 J."
            }
        ],
        "status": "Completed",
        "score": {
            "correct": 3,
            "total": 3,
            "percentage": 100,
            "display": "3 / 3 (100%)"
        },
        "user_answers": {"1": 0, "2": 1, "3": 1},
        "created_at": "2026-11-22T14:30:00",
        "completed_at": "2026-11-22T14:35:00"
    },
    {
        "id": "quiz-init-2",
        "user_id": "u-student-1",
        "user_name": "Alex Rivera",
        "topic": "Loops in Computer Science",
        "subject": "Computer Science",
        "difficulty": "Easy",
        "question_count": 3,
        "questions": [
            {
                "id": 1,
                "question": "What is the primary function of a while loop in programming?",
                "options": [
                    "To declare database tables",
                    "To execute code repeatedly as long as a condition evaluates to true",
                    "To compile binary executables",
                    "To format text strings"
                ],
                "correct_index": 1,
                "explanation": "A while loop repeats its enclosed code block while its conditional expression remains true."
            },
            {
                "id": 2,
                "question": "What causes an infinite loop in a program?",
                "options": [
                    "A loop condition that never becomes false",
                    "A variable that is converted to an integer",
                    "Using a descriptive variable name",
                    "Printing output to console"
                ],
                "correct_index": 0,
                "explanation": "An infinite loop occurs when the loop condition is always true or its increment/termination condition is absent."
            },
            {
                "id": 3,
                "question": "In Python, which keyword immediately exits the nearest enclosing loop?",
                "options": [
                    "continue",
                    "pass",
                    "break",
                    "return_loop"
                ],
                "correct_index": 2,
                "explanation": "The break statement abruptly terminates the execution of the loop."
            }
        ],
        "status": "Completed",
        "score": {
            "correct": 2,
            "total": 3,
            "percentage": 67,
            "display": "2 / 3 (67%)"
        },
        "user_answers": {"1": 1, "2": 0, "3": 0},
        "created_at": "2026-11-23T11:15:00",
        "completed_at": "2026-11-23T11:20:00"
    }
]

users_col = SafeCollection(raw_db["users"], initial_users)
doubts_col = SafeCollection(raw_db["doubts"], initial_doubts)
subjects_col = SafeCollection(raw_db["subjects"], initial_subjects)
notifications_col = SafeCollection(raw_db["notifications"], initial_notifications)
settings_col = SafeCollection(raw_db["settings"], initial_settings)
quizzes_col = SafeCollection(raw_db["quizzes"], initial_quizzes)

def init_db():
    if is_mongo_alive():
        try:
            if raw_db["users"].count_documents({}) == 0:
                raw_db["users"].insert_many(initial_users)
            if raw_db["subjects"].count_documents({}) == 0:
                raw_db["subjects"].insert_many(initial_subjects)
            if raw_db["doubts"].count_documents({}) == 0:
                raw_db["doubts"].insert_many(initial_doubts)
            if raw_db["notifications"].count_documents({}) == 0:
                raw_db["notifications"].insert_many(initial_notifications)
            if raw_db["settings"].count_documents({}) == 0:
                raw_db["settings"].insert_many(initial_settings)
            if raw_db["quizzes"].count_documents({}) == 0:
                raw_db["quizzes"].insert_many(initial_quizzes)
            for col in [users_col, subjects_col, doubts_col, notifications_col, settings_col, quizzes_col]:
                col.pull_from_mongo()
        except Exception:
            pass
