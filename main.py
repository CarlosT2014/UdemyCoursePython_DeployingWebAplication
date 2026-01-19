from datetime import date
from flask import Flask, abort, request, render_template, redirect, url_for, flash
from flask_bootstrap import Bootstrap5
from flask_ckeditor import CKEditor
# from flask_gravatar import Gravatar
import hashlib
from flask_login import UserMixin, login_user, LoginManager, current_user, logout_user
#  from flask_sqlalchemy import SQLAlchemy
# from sqlalchemy.orm import relationship, DeclarativeBase, Mapped, mapped_column
# from sqlalchemy import Integer, String, Text
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
# Import your forms from the forms.py
from forms import CreatePostForm, RegisterForm, LoginForm, CommentForm
import sqlite3
import database_actions as dbc
from dotenv import load_dotenv
import os
import smtplib, ssl

load_dotenv()
app = Flask(__name__)

APP_KEY = os.getenv("FLASK_KEY")
app.config['SECRET_KEY'] = os.getenv("APP_KEY")

ckeditor = CKEditor(app)
Bootstrap5(app)

# DATABASE
# CREATE TABLES
with sqlite3.connect("./instance/posts.db") as db:
    # VERY IMPORTANT — enable foreign key constraints
    db.execute("PRAGMA foreign_keys = ON;")

    cursor = db.cursor()

    # USERS TABLE (parent)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY,
            email VARCHAR(100) NOT NULL UNIQUE,
            password VARCHAR(100) NOT NULL,
            name VARCHAR(100) NOT NULL
        );
    """)

    # BLOG POSTS TABLE (child of users)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS blog_posts (
            id INTEGER PRIMARY KEY,
            author_id INTEGER NOT NULL,
            title VARCHAR(250) NOT NULL UNIQUE,
            subtitle VARCHAR(250) NOT NULL,
            date VARCHAR(250) NOT NULL,
            body TEXT NOT NULL,
            img_url VARCHAR(250) NOT NULL,

            FOREIGN KEY (author_id) REFERENCES users(id)
                ON DELETE CASCADE
                ON UPDATE CASCADE
        );
    """)

    # COMMENTS TABLE (child of users and blog_posts)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS comments (
            id INTEGER PRIMARY KEY,
            author_id INTEGER NOT NULL,
            text TEXT NOT NULL,
            post_id INTEGER NOT NULL,

            FOREIGN KEY (author_id) REFERENCES users(id)
                ON DELETE CASCADE
                ON UPDATE CASCADE,

            FOREIGN KEY (post_id) REFERENCES blog_posts(id)
                ON DELETE CASCADE
                ON UPDATE CASCADE
        );
    """)

class User(UserMixin):
    def __init__(self, id, email, password, name):
        self.id = id
        self.email = email
        self.password = password
        self.name = name
        # self.posts = []

class BlogPost:
    def __init__(self, post_id, author, title, subtitle, date, body, img_url):
        self.id = post_id
        self.author = author           # User object
        self.author_id = author.id     # keep the FK for SQLite
        self.title = title
        self.subtitle = subtitle
        self.date = date
        self.body = body
        self.img_url = img_url

class Comment:
    def __init__(self, comment_id, text, author, post):
        self.id = comment_id
        self.text = text
        # object references
        self.author = author        # User object
        self.post = post            # BlogPost object
        # FKs for SQLite
        self.author_id = author.id
        self.post_id = post.id

# Configure Flask-Login
login_manager = LoginManager()
login_manager.init_app(app)

# Como Flask-Gravatar não é compatível com versões recentes do Flask, criei uma função própria:
# Recebe um e‑mail.
# Normaliza (strip + lower).
# Calcula o md5 do e‑mail.
# Devolve o URL completo do Gravatar para esse e‑mail, com size, default e rating configuráveis.
# Isto é o que a extensão Flask-Gravatar faz internamente: gerar o URL do avatar a partir do e‑mail.

def gravatar_url(email, size=100, default="retro", rating="g"):
    email = (email or "").strip().lower()
    email_hash = hashlib.md5(email.encode("utf-8")).hexdigest()
    return f"https://www.gravatar.com/avatar/{email_hash}?s={size}&d={default}&r={rating}"

# Isto substitui a classe Gravatar: em vez de usares a extensão, passas diretamente uma função ao Jinja,
# e no template "<img src="{{ gravatar(comment.author.email) }}">"
# Ou seja, # A classe Gravatar (extensão) faria este trabalho automaticamente, mas a função gravatar_url + context_processor
# faz manualmente a mesma coisa - gerar o URL da imagem de Gravatar a partir do e‑mail:
# - Um context processor em Flask devolve um dicionário de variáveis/funções que
#   ficam automaticamente disponíveis em todos os templates Jinja.
# - return dict(gravatar=gravatar_url) significa: “No contexto dos templates, a palavra gravatar vai referir‑se à função gravatar_url.”
# Resultado: dentro dos templates e possível escrever: "<img src="{{ gravatar(comment.author.email) }}">"

@app.context_processor
def inject_gravatar():
    return dict(gravatar=gravatar_url)

# Create a user_loader callback
# Requests (GET, POST, etc.) causes Flask-Login to read the cookie sent by the browser, and will need to recreate the
# current_user object
# The load_user(user_id) function will be used to look up the user in database, recreate the full user object in memory,
# and assign it to current_user.
@login_manager.user_loader
def load_user(user_id):
    """Return a User object for the given user_id, or None if not found."""
    print("Load User: user_id", user_id)
    with sqlite3.connect("./instance/posts.db") as db:
        # By default, fetching a row from sqlite3 returns a tuple
        # With '.row_factory' SQLite returns each row as a special object that behaves like both a tuple and a dictionary (
        # which allows accessing columns by name)
        db.row_factory = sqlite3.Row
        cursor = db.cursor()

        # user_id is received as a string from Flask‑Login
        # However, SQLite will happily compare the integer column with a string
        # that looks like a number, so it still works (int(user_int)) is not necessary
        cursor.execute("SELECT id, email, password, name FROM users WHERE id = ?", (int(user_id),))
        row = cursor.fetchone() # It would get one row in a tuple of column values, but with row_factory it
                                # has additionally dict-like access using columns names

        if row:
            print("Load user: ", row[0], row[1], row[2], row[3])
            return User(id=row[0], email=row[1], password=row[2], name=row[3])
        return None


# Create admin-only decorator
def admin_only(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        # If id is not 1 or is not authenticated then return abort with 403 error
        if not current_user.is_authenticated or current_user.id != 1:
            return abort(403)
        # Otherwise continue with the route function
        return f(*args, **kwargs)

    return decorated_function


# Use Werkzeug to hash the user's password when creating a new user.
@app.route('/register', methods=["GET", "POST"])
def register():

    print("Register --- Request Method: ", request.method)
    form = RegisterForm()

    if form.validate_on_submit():

        # validate_on_submit() returns True when:
        #   – request.method is POST
        #   – form passes all validators
        # It's shorthand for "request.method == 'POST' and form.validate()"
        # Validation occurs when the form is submitted with valid data (POST request).


        # Verify if the email already exists
        with sqlite3.connect("./instance/posts.db") as db:
            # With '.row_factory' SQLite returns each row as a special object that behaves like both a tuple and a dictionary.
            # Allows accessing columns by name
            db.row_factory = sqlite3.Row
            cursor = db.cursor()
            cursor.execute("SELECT id, email, password, name FROM users WHERE email = ?", (form.email.data,))
            # fetchone() will only return one row at a time.
            row = cursor.fetchone()

        if row:
            # User already exists
            flash("You've already signed up with that email, log in instead!")
            return redirect(url_for('login'))

        # Hashing and salting the password entered by the user
        hash_and_salted_password = generate_password_hash(
            request.form.get('password'),
            method='pbkdf2:sha256',
            salt_length=8
        )

        print("Hash and Salted Password", hash_and_salted_password)


        insert_data = (form.name.data, form.email.data, hash_and_salted_password)
        success, err_msg, html_code, new_id = dbc.insert_user(insert_data)

        print(f"success {success}, err_msg {err_msg}, html_code {html_code}, new_id {new_id}")

        if not success:
            flash(f"{err_msg} HTML Code: {html_code}")
            return redirect(url_for('register'))
            # return err_msg, html_code

        # Log in and authenticate user after adding details to database.
        new_user = User(
            id=new_id,
            email=form.email.data,
            name=form.name.data,
            password=hash_and_salted_password,
        )

        # After login_user(user) Flask-Login stores the user’s ID in the session cookie
        # It doesn’t call load_user() at that moment — it trusts user object, but it will call it
        # on the next request to rebuild it.
        login_user(new_user)

        return redirect(url_for("get_all_posts"))

    # Passing True or False if the user is authenticated.
    # "render_template("register.html", form=form, current_user=current_user)"
    # It is not necessary to explicitly pass current_user to render_template() in order to use it in
    # the Flask templates. Flask-Login automatically makes current_user available in all Jinja2
    # templates by injecting it through a context processor when Flask-Login is initialized with
    # LoginManager(app) and login_manager.init_app(app)
    return render_template("register.html", form=form)


# Retrieve a user from the database based on their email.
@app.route('/login', methods=["GET", "POST"])
def login():

    print("Login --- Request Method: ", request.method)
    form = LoginForm()

    if form.validate_on_submit():

        # validate_on_submit() returns True when:
        #   – request.method is POST
        #   – form passes all validators
        # It's shorthand for "request.method == 'POST' and form.validate()"
        # Validation occurs when the form is submitted with valid data (POST request).


        # Find user by email entered.
        with sqlite3.connect("./instance/posts.db") as db:
            # With '.row_factory' SQLite returns each row as a special object that behaves like both a tuple and a dictionary.
            # Allows accessing columns by name
            db.row_factory = sqlite3.Row
            cursor = db.cursor()
            cursor.execute("SELECT id, email, password, name FROM users WHERE email = ?", (form.email.data,))
            # fetchone() will only return one row at a time.
            row = cursor.fetchone()

        # Check email
        # Check stored password hash against entered password hashed.

        # In case of error the statement "return redirect(url_for('login'))" should
        # be used instead of "return render_template("login.html")".
        # This ends the POST phase and tells the browser to make a new request.
        # With "return redirect(url_for('login'))", Flask sends back a 302 Redirect
        # response to the browser, which receives that and automatically makes a new
        # GET request to /login, which runs again, but this time executing "return
        # render_template("login.html")", cleanly displaying the page again, along
        # with any flashed messages.

        # Flask’s flash() system stores messages for the next request. Redirecting creates that
        # “next request” automatically. Flask’s flash() massages requires some changes
        # in login.html

        if not row:
            # print("That email does not exist, please try again.")
            flash("That email does not exist, please try again.")
            return redirect(url_for('login'))

        if not check_password_hash(row[2], form.password.data):
            flash('Password incorrect, please try again.')
            return redirect(url_for('login'))

        user = User(id=row[0], email=row[1], password=row[2], name=row[3])
        print("Login User 1: ", row[0], row[1], row[2], row[3])
        # After login_user(user) Flask-Login stores the user’s ID in the session cookie
        # It doesn’t call load_user() at that moment — it trusts user object, but it will call it
        # on the next request to rebuild it.
        login_user(user)
        return redirect(url_for("get_all_posts"))

    return render_template("login.html", form=form)


@app.route('/logout')
def logout():
    logout_user()
    return redirect(url_for('get_all_posts'))


@app.route('/')
def get_all_posts():

    # Connect
    with sqlite3.connect("./instance/posts.db") as db:
        # With '.row_factory' SQLite returns each row as a special object that behaves like both a tuple and a dictionary.
        # Allows accessing columns by name
        db.row_factory = sqlite3.Row
        posts_cursor = db.cursor()

        # Read all posts
        posts_cursor.execute("SELECT id, author_id, title, subtitle, date, body, img_url FROM blog_posts ORDER BY id DESC")
        posts = []
        for row in posts_cursor.fetchall():
            # Load author
            author_cursor = db.execute("SELECT id, email, password, name FROM users WHERE id = ?", (row["author_id"],))
            author_row = author_cursor.fetchone()
            author = User(author_row["id"], author_row["email"], author_row["password"], author_row["name"])
            posts.append(
                BlogPost(row["id"], author, row["title"], row["subtitle"], row["date"], row["body"], row["img_url"]))

    print("Get All Posts:")
    for post in posts:
        print(f"ID: {post.id}, Title: {post.title}, Subtitle: {post.subtitle}, "
              f"Author: {post.author.name}, Author ID: {post.author_id}, Date: {post.date}, "
              f"Body: {post.body}, Image URL: {post.img_url}")

    # It is not necessary to explicitly pass current_user to render_template() in order to use it in
    # the Flask templates. Flask-Login automatically makes current_user available in all Jinja2
    # templates by injecting it through a context processor when Flask-Login is initialized with
    # LoginManager(app) and login_manager.init_app(app)

    return render_template("index.html", all_posts=posts)


# Allow logged-in users to comment on posts
@app.route("/post/<int:post_id>", methods=["GET", "POST"])
def show_post(post_id):

    with sqlite3.connect("./instance/posts.db") as db:
        # With '.row_factory' SQLite returns each row as a special object that behaves like both a tuple and a dictionary.
        # Allows accessing columns by name
        db.row_factory = sqlite3.Row

        # Post
        post_cursor = db.execute(
            "SELECT id, author_id, title, subtitle, date, body, img_url FROM blog_posts WHERE id = ?",
            (post_id,)
        )
        post_row = post_cursor.fetchone()  # gets one row in a dictionary

        print("Row: ", post_row)

        # Load author of the post
        author_cursor = db.execute(
            "SELECT id, email, password, name FROM users WHERE id = ?",
            (post_row["author_id"],)
        )
        author_row = author_cursor.fetchone()
        post_author = User(author_row["id"], author_row["email"], author_row["password"], author_row["name"])

        requested_post = BlogPost(
            post_row["id"], post_author, post_row["title"], post_row["subtitle"], post_row["date"], post_row["body"], post_row["img_url"]
        )

        # print("Requested Post:")
        # print(requested_post)

        # comments for this post
        comments_cursor = db.execute(
            "SELECT id, author_id, text, post_id FROM comments WHERE post_id = ?",
            (post_id,)
        )
        comments = []
        for comments_row in comments_cursor.fetchall():
            # Load author of comment and post
            comm_author_cursor = db.execute("SELECT id, email, password, name FROM users WHERE id = ?",
                                         (comments_row["author_id"],))
            comm_author_row = comm_author_cursor.fetchone()
            comm_author = User(comm_author_row["id"], comm_author_row["email"], comm_author_row["password"], comm_author_row["name"])

            print("Show Post (Comment Id: ", comments_row["id"], comments_row["text"])
            comments.append(Comment(comments_row["id"], comments_row["text"], comm_author, requested_post))

        comment_form = CommentForm()
        if comment_form.validate_on_submit():

            # validate_on_submit() returns True when:
            # – request.method is POST
            # – form passes all validators
            # It's shorthand for "request.method == 'POST' and form.validate()"
            # Validation occurs when the form is submitted with valid data (POST request).

            if not current_user.is_authenticated:
                flash("You need to login or register to comment.")
                return redirect(url_for("login"))

            # If the form was submitted and is valid
            # If the user is logged in
            # Creates a new comment

            insert_data = (comment_form.comment_text.data, current_user.id, requested_post.id)
            success, ret_msg, html_code, new_id = dbc.insert_comment(insert_data)

            if not success:
                return ret_msg, html_code

            # After the new comment has been inserted, redirects back to the same post,
            # so the new comment appears in the list
            return redirect(url_for("show_post", post_id=post_id))

        # The following block is executed on a GET request or if the form submission
        # fails validation.
        # It is not necessary to explicitly pass current_user to render_template() in order to use it in
        # the Flask templates. Flask-Login automatically makes current_user available in all Jinja2
        # templates by injecting it through a context processor when Flask-Login is initialized with
        # LoginManager(app) and login_manager.init_app(app)

        return render_template(
            "post.html",
            post=requested_post,
            form=comment_form,
            comments=comments
        )


# Uses a decorator @admin_only so only an admin user can create new posts
# The statement  '{% if current_user.id == 1%}' in index.html only hides the
# button to create a new post, but without the decorator it would be possible
# to access directly the URL /new-post.
@app.route("/new-post", methods=["GET", "POST"])
@admin_only
def add_new_post():

    form = CreatePostForm()
    if form.validate_on_submit():

        # validate_on_submit() returns True when:
        #   – request.method is POST
        #   – form passes all validators
        # It's shorthand for "request.method == 'POST' and form.validate()"
        # Validation occurs when the form is submitted with valid data (POST request).

        with sqlite3.connect("./instance/posts.db") as db:
            # With '.row_factory' SQLite returns each row as a special object that behaves like both a tuple and a dictionary.
            # Allows accessing columns by name
            db.row_factory = sqlite3.Row

            # Load current user as author
            author_cursor = db.execute("SELECT id, email, password, name FROM users WHERE id = ?", (current_user.id,))
            author_row = author_cursor.fetchone()
            author = User(author_row["id"], author_row["email"], author_row["password"], author_row["name"])

            post_date = date.today().strftime("%B %d, %Y")

            insert_data = (form.title.data, form.subtitle.data, post_date, form.body.data, form.img_url.data, author.id)
            success, ret_msg, html_code, new_id = dbc.insert_post(insert_data)

            if not success:
                return ret_msg, html_code

        # Only gets here (after a PUT) if there were no errors
        return redirect(url_for("get_all_posts"))

    # The following block is executed on a GET request or if the form submission fails validation.
    # The 'is_submitted()' statement returns True when the form has been submitted, but doesn’t check if the submission was valid.
    # A form is only considered “submitted” when the request method is POST, PUT, PATCH, or DELETE.
    # If edit_form.is_submitted() is True ( method is POST, PUT, PATCH, or DELETE) at this point
    # means the previous submission was NOT valid.
    # If submission was NOT valid errors have occurred, error messages are displayed.

    if form.is_submitted():
        flash("Please correct the errors below.", "danger")

    # The following block is executed on a GET request or on a PUT request with validation issues
    # (in this last case it renders the same form with validation messages)
    return render_template("make-post.html", form=form)

# Uses a decorator @admin_only so only an admin user can edit a post
@app.route("/edit-post/<int:post_id>", methods=["GET", "POST"])
@admin_only
def edit_post(post_id):
     
    with sqlite3.connect("./instance/posts.db") as db:
        # With '.row_factory' SQLite returns each row as a special object that behaves like both a tuple and a dictionary.
        # Allows accessing columns by name
        db.row_factory = sqlite3.Row

        # Post
        post_cursor = db.execute(
            "SELECT id, author_id, title, subtitle, date, body, img_url FROM blog_posts WHERE id = ?",
            (post_id,)
        )
        post_row = post_cursor.fetchone()  # gets one row in a dictionary

        print("Row: ", post_row)

        # Load author of the post
        author_cursor = db.execute(
            "SELECT id, email, password, name FROM users WHERE id = ?",
            (post_row["author_id"],)
        )
        author_row = author_cursor.fetchone()
        post_author = User(author_row["id"], author_row["email"], author_row["password"], author_row["name"])

        requested_post = BlogPost(
            post_row["id"], post_author, post_row["title"], post_row["subtitle"], post_row["date"], post_row["body"], post_row["img_url"]
        )

    edit_form = CreatePostForm()

    # validate_on_submit() returns True when:
    #   – request.method is POST
    #   – form passes all validators
    # It's shorthand for "request.method == 'POST' and form.validate()"
    # Validation occurs when the form is submitted with valid data (POST request).
    if edit_form.validate_on_submit():

        #                 UPDATE blog_posts
        #                 SET title = ?, subtitle = ?, img_url = ?, body = ?
        #                 WHERE id = ?

        update_data = (edit_form.title.data, edit_form.subtitle.data, edit_form.img_url.data, edit_form.body.data, post_id)

        success, ret_msg, html_code = dbc.update_post(update_data)

        if not success:
            return ret_msg, html_code

        # Only gets here (after a PUT) if there were no errors
        return redirect(url_for("show_post", post_id=post_id))

    # The following block is executed on a GET request or if the form submission fails validation.
    # The 'is_submitted()' statement returns True when the form has been submitted, but doesn’t check if the submission was valid.
    # A form is only considered “submitted” when the request method is POST, PUT, PATCH, or DELETE.
    # If edit_form.is_submitted() is True ( method is POST, PUT, PATCH, or DELETE) at this point
    # means the previous submission was NOT valid.
    # If submission was NOT valid errors occur, error messages are displayed.

    if edit_form.is_submitted(): # Method PUT with errors
        # return f"<h3>There are errors in submission </h3>", 500
        flash("Please correct the errors below.", "danger")
    else: # Method GET

        edit_form.title.data = requested_post.title
        edit_form.subtitle.data = requested_post.subtitle
        edit_form.img_url.data = requested_post.img_url
        edit_form.body.data = requested_post.body

    # The following block is executed on a GET request or on a PUT request with validation issues
    # (in this last case it renders the same form with validation messages)
    return render_template("make-post.html", form=edit_form, is_edit=True)


# Uses a decorator @admin_only so only an admin user can delete a post
@app.route("/delete/<int:post_id>")
@admin_only
def delete_post(post_id):

    delete_data = (post_id,)

    success, ret_msg, html_code = dbc.delete_post(delete_data)

    if not success:
        return ret_msg, html_code

    return redirect(url_for('get_all_posts'))


@app.route("/about")
def about():
    return render_template("about.html")

smtp_server = os.environ["EMAIL_PROVIDER_SMTP_ADDRESS"]
port = int(os.environ["EMAIL_PROVIDER_SMTP_PORT"])  # For starttls
sender_email = os.environ["MY_EMAIL"]
to = os.environ["MY_EMAIL"]
email_password = os.environ["MY_EMAIL_PASSWORD"]


@app.route("/contact", methods=["GET", "POST"])
def contact():
    if request.method == "POST":
        data = request.form
        send_email(data["name"], data["email"], data["phone"], data["message"])
        return render_template("contact.html", msg_sent=True)
    return render_template("contact.html", msg_sent=False)

def send_email(name, email, phone, message):

    # Create a secure SSL context
    context = ssl.create_default_context()

    subject = "New Message"
    body = f"Name: {name}\nEmail: {email}\nPhone: {phone}\nMessage:{message}"

    # Prepare the email message with headers
    
    email_message = f"From: {sender_email}\nTo: {to}\nSubject: {subject}\n\n{body}"

    # email_message = (
    #     f"From: {sender_email}\r\n"
    #     f"To: {to}\r\n"
    #     f"Subject: {subject}\r\n"
    #     f"\r\n"
    #     f"{body}"
    # )

    try:
        with smtplib.SMTP(smtp_server, port) as connection:
            connection.starttls(context=context)  # Secure the connection
            connection.ehlo()
            connection.login(sender_email, email_password)
            connection.sendmail(
                from_addr=sender_email,
                to_addrs=to,
                msg=email_message
            )
    except Exception as e:
        # Print any error messages to stdout
        print(e)

if __name__ == '__main__':
    # host="127.0.0.1"
    # app.run(debug=True, port=8000)
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1", port=8000)

