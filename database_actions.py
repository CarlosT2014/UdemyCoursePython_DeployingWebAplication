import sqlite3

# When a function is called inside a try block, all exceptions raised
# within that function will be caught by the surrounding try-except
# block, even if the function is defined elsewhere or is defined as
# an inner function. Exceptions in Python propagate upward until they
# are either handled by an except block or cause the program to crash
# if unhandled.

def handle_db_exceptions(func):
    """
    Wrapper to handle db exceptions in a consistent way for insert, update, delete.
    The wrapped function should return (True, None, ret, [optional new_id]) on success,
    or raise exceptions otherwise.
    """
    try:
        return func()
    except sqlite3.IntegrityError as e:
        return False, f"IntegrityError: {e}", 400, None
    except sqlite3.OperationalError as e:
        return False, f"OperationalError: {e}", 500, None
    except sqlite3.ProgrammingError as e:
        return False, f"ProgrammingError: {e}", 500, None
    except sqlite3.Error as e:
        return False, f"Database Error: {e}", 500, None
    except Exception as e:
        return False, f"Other Error: {e}", 500, None



def insert_user(data):
    def do_insert():
        with sqlite3.connect("./instance/posts.db") as db:
            cursor = db.cursor()

            sql_statement = """
                INSERT INTO users (name, email, password) 
                VALUES (?, ?, ?)
            """
            ret = 201
            cursor.execute(sql_statement, data)
            db.commit()
            new_id = cursor.lastrowid
            return True, None, ret, new_id

    return handle_db_exceptions(do_insert)

def insert_comment(data):
    def do_insert():
        with sqlite3.connect("./instance/posts.db") as db:
            cursor = db.cursor()

            sql_statement = """
                INSERT INTO comments (text, author_id, post_id)
                VALUES (?, ?, ?)
            """

            ret = 201
            cursor.execute(sql_statement, data)
            db.commit()
            new_id = cursor.lastrowid
            return True, None, ret, new_id

    return handle_db_exceptions(do_insert)

def insert_post(data):
    def do_insert():
        with sqlite3.connect("./instance/posts.db") as db:
            cursor = db.cursor()

            sql_statement = """
                INSERT INTO blog_posts (title, subtitle, date, body, img_url, author_id)
                VALUES (?, ?, ?, ?, ?, ?)
            """

            ret = 201
            cursor.execute(sql_statement, data)
            db.commit()
            new_id = cursor.lastrowid
            return True, None, ret, new_id

    return handle_db_exceptions(do_insert)


def update_post(data):
    # The following function is defined here,
    # but this function is call in handle_db_exceptions(do_update)
    def do_update():
        with sqlite3.connect("./instance/posts.db") as db:
            cursor = db.cursor()

            sql_statement = """
                UPDATE blog_posts
                SET title = ?, subtitle = ?, img_url = ?, body = ?
                WHERE id = ?
            """
            ret = 200

            cursor.execute(sql_statement, data)
            db.commit()
            return True, None, ret, None

    # The outer function returns without new_id, so strip it.
    success, err_msg, status_code, _ = handle_db_exceptions(do_update)
    return success, err_msg, status_code


def delete_post(data):
    def do_delete():
        with sqlite3.connect("./instance/posts.db") as db:
            cursor = db.cursor()

            cursor.execute("PRAGMA foreign_keys = ON;")

            sql_statement = """
                DELETE FROM blog_posts WHERE id=?
            """
         
            ret = 204
            cursor.execute(sql_statement, data)
            db.commit()
            return True, None, ret, None

    success, err_msg, status_code, _ = handle_db_exceptions(do_delete)
    return success, err_msg, status_code
