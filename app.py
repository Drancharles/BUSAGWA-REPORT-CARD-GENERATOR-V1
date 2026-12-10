import os, secrets, string
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, flash, session, send_file, abort
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-this-secret-before-deploying")
db_url = os.environ.get("DATABASE_URL", "sqlite:///busagwa.db")
if db_url.startswith("postgres://"):
    db_url = db_url.replace("postgres://", "postgresql://", 1)
app.config["SQLALCHEMY_DATABASE_URI"] = db_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
db = SQLAlchemy(app)
UPLOAD_DIR = os.path.join(app.root_path, "static", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

# Starter subject bank. Schools can add/edit subjects to match their approved scheme.
UGANDA_SUBJECTS = {
 "Nursery / Pre-primary": ["Language Activities", "Mathematical Activities", "Environmental Activities", "Creative Activities", "Physical Development", "Religious Education", "Literacy"],
 "Lower Primary (P1-P3)": ["Literacy I", "Literacy II", "Numeracy", "English", "Local Language", "Religious Education", "Physical Education", "Creative Arts", "Environmental Studies"],
 "Upper Primary (P4-P7)": ["English", "Mathematics", "Science", "Social Studies", "Religious Education", "Local Language", "Physical Education", "Technology and Design"],
 "Lower Secondary (S1-S2)": ["English Language", "Mathematics", "Biology", "Chemistry", "Physics", "Geography", "History", "Political Education", "Entrepreneurship", "ICT", "Agriculture", "Fine Art", "Physical Education", "Religious Education", "Kiswahili", "Literature in English"],
 "Upper Secondary (S3-S4)": ["English Language", "Mathematics", "Biology", "Chemistry", "Physics", "Geography", "History", "Entrepreneurship", "ICT", "Agriculture", "Fine Art", "Physical Education", "Religious Education", "Kiswahili", "Literature in English"],
 "Advanced Level (S5-S6)": ["General Paper", "Subsidiary Mathematics", "ICT", "Physics", "Chemistry", "Biology", "Economics", "Entrepreneurship Education", "History", "Geography", "Divinity", "Literature in English", "Agriculture", "Mathematics"]
}

class School(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(180), nullable=False)
    motto = db.Column(db.String(180))
    email = db.Column(db.String(180), unique=True, nullable=False)
    address = db.Column(db.String(250))
    phone = db.Column(db.String(50))
    code = db.Column(db.String(24), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    badge = db.Column(db.String(255))
    active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Student(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    school_id = db.Column(db.Integer, db.ForeignKey("school.id"), nullable=False)
    admission_no = db.Column(db.String(80), nullable=False)
    name = db.Column(db.String(180), nullable=False)
    class_name = db.Column(db.String(80), nullable=False)
    level = db.Column(db.String(100), nullable=False)
    gender = db.Column(db.String(30))
    dob = db.Column(db.String(30))
    photo = db.Column(db.String(255))
    guardian = db.Column(db.String(180))
    guardian_phone = db.Column(db.String(50))
    UNIQUE = db.UniqueConstraint("school_id", "admission_no", name="uq_school_admission")

class Subject(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    school_id = db.Column(db.Integer, db.ForeignKey("school.id"), nullable=False)
    level = db.Column(db.String(100), nullable=False)
    name = db.Column(db.String(120), nullable=False)

class Mark(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey("subject.id"), nullable=False)
    term = db.Column(db.String(40), nullable=False)
    year = db.Column(db.Integer, nullable=False)
    score = db.Column(db.Float, nullable=False)
    out_of = db.Column(db.Float, default=100)
    teacher_remark = db.Column(db.String(250))
    __table_args__ = (db.UniqueConstraint("student_id", "subject_id", "term", "year", name="uq_student_subject_term"),)

def current_school():
    return db.session.get(School, session.get("school_id")) if session.get("school_id") else None

def school_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_school():
            return redirect(url_for("login"))
        if not current_school().active:
            session.clear()
            flash("This school account is currently suspended. Contact support.", "error")
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper

def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("admin"):
            return redirect(url_for("admin_login"))
        return fn(*args, **kwargs)
    return wrapper

def make_code():
    alphabet = string.ascii_uppercase + string.digits
    while True:
        code = "BUS-" + "".join(secrets.choice(alphabet) for _ in range(8))
        if not School.query.filter_by(code=code).first():
            return code

def grade(score, out_of=100, level=""):
    pct = (float(score) / float(out_of) * 100) if out_of else 0
    # Broad configurable percentage bands; schools should confirm policy for their level.
    if pct >= 80: return "A", "Excellent"
    if pct >= 70: return "B", "Very Good"
    if pct >= 60: return "C", "Good"
    if pct >= 50: return "D", "Fair"
    if pct >= 40: return "E", "Needs Improvement"
    return "F", "Needs Support"

@app.context_processor
def inject_globals():
    return {"levels": list(UGANDA_SUBJECTS.keys()), "school": current_school(), "version": "V1.190"}

@app.route("/")
def home():
    return render_template("home.html")

@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        name = request.form.get("name","").strip()
        email = request.form.get("email","").strip().lower()
        password = request.form.get("password","")
        if not name or not email or len(password) < 8:
            flash("Enter school name, a valid email and a password of at least 8 characters.", "error")
        elif School.query.filter_by(email=email).first():
            flash("An account with that email already exists.", "error")
        else:
            school = School(name=name, motto=request.form.get("motto"), email=email,
                address=request.form.get("address"), phone=request.form.get("phone"),
                code=make_code(), password_hash=generate_password_hash(password))
            db.session.add(school); db.session.commit()
            session["school_id"] = school.id
            flash(f"School registered. Your permanent login code is {school.code}. Save it safely.", "success")
            return redirect(url_for("dashboard"))
    return render_template("signup.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        code = request.form.get("code","").strip().upper()
        password = request.form.get("password","")
        school = School.query.filter_by(code=code).first()
        if school and school.active and check_password_hash(school.password_hash, password):
            session.clear(); session["school_id"] = school.id
            return redirect(url_for("dashboard"))
        flash("Login details are incorrect or the school account is suspended.", "error")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))

@app.route("/dashboard")
@school_required
def dashboard():
    s = current_school()
    students = Student.query.filter_by(school_id=s.id).order_by(Student.class_name, Student.name).all()
    subjects = Subject.query.filter_by(school_id=s.id).count()
    return render_template("dashboard.html", students=students, subjects=subjects)

@app.route("/school/profile", methods=["GET","POST"])
@school_required
def profile():
    s = current_school()
    if request.method == "POST":
        s.name=request.form.get("name",s.name).strip()
        s.motto=request.form.get("motto")
        s.address=request.form.get("address")
        s.phone=request.form.get("phone")
        f=request.files.get("badge")
        if f and f.filename:
            filename=secure_filename(f.filename)
            filename=f"{s.id}_badge_{secrets.token_hex(4)}_{filename}"
            f.save(os.path.join(UPLOAD_DIR,filename)); s.badge=filename
        db.session.commit(); flash("School profile updated.", "success")
        return redirect(url_for("profile"))
    return render_template("profile.html")

@app.route("/students", methods=["GET","POST"])
@school_required
def students():
    s=current_school()
    if request.method=="POST":
        f=request.files.get("photo"); photo=None
        if f and f.filename:
            filename=f"{s.id}_student_{secrets.token_hex(4)}_{secure_filename(f.filename)}"
            f.save(os.path.join(UPLOAD_DIR,filename)); photo=filename
        student=Student(school_id=s.id, admission_no=request.form.get("admission_no","").strip(),
            name=request.form.get("name","").strip(), class_name=request.form.get("class_name","").strip(),
            level=request.form.get("level",""), gender=request.form.get("gender"), dob=request.form.get("dob"),
            guardian=request.form.get("guardian"), guardian_phone=request.form.get("guardian_phone"), photo=photo)
        if not student.admission_no or not student.name or not student.class_name:
            flash("Admission number, learner name and class are required.", "error")
        else:
            db.session.add(student)
            try: db.session.commit(); flash("Learner saved.", "success")
            except Exception: db.session.rollback(); flash("That admission number is already in use in this school.", "error")
        return redirect(url_for("students"))
    rows=Student.query.filter_by(school_id=s.id).order_by(Student.class_name,Student.name).all()
    return render_template("students.html", students=rows)

@app.route("/students/<int:sid>/delete", methods=["POST"])
@school_required
def delete_student(sid):
    st=Student.query.filter_by(id=sid,school_id=current_school().id).first_or_404()
    Mark.query.filter_by(student_id=st.id).delete()
    db.session.delete(st); db.session.commit(); flash("Learner deleted.", "success")
    return redirect(url_for("students"))

@app.route("/subjects", methods=["GET","POST"])
@school_required
def subjects():
    s=current_school()
    if request.method=="POST":
        level=request.form.get("level"); name=request.form.get("name","").strip()
        if level not in UGANDA_SUBJECTS or not name:
            flash("Choose a curriculum level and enter a subject.", "error")
        elif Subject.query.filter_by(school_id=s.id,level=level,name=name).first():
            flash("That subject already exists.", "error")
        else:
            db.session.add(Subject(school_id=s.id,level=level,name=name)); db.session.commit()
            flash("Subject added.", "success")
        return redirect(url_for("subjects"))
    # Seed subject bank on first visit for each level
    for level, names in UGANDA_SUBJECTS.items():
        for name in names:
            if not Subject.query.filter_by(school_id=s.id,level=level,name=name).first():
                db.session.add(Subject(school_id=s.id,level=level,name=name))
    db.session.commit()
    rows=Subject.query.filter_by(school_id=s.id).order_by(Subject.level,Subject.name).all()
    return render_template("subjects.html", subjects=rows)

@app.route("/subjects/<int:subid>/delete", methods=["POST"])
@school_required
def delete_subject(subid):
    sub=Subject.query.filter_by(id=subid,school_id=current_school().id).first_or_404()
    if Mark.query.filter_by(subject_id=sub.id).first():
        flash("Cannot delete a subject that already has marks.", "error")
    else:
        db.session.delete(sub); db.session.commit(); flash("Subject removed.", "success")
    return redirect(url_for("subjects"))

@app.route("/marks", methods=["GET","POST"])
@school_required
def marks():
    s=current_school()
    if request.method=="POST":
        student=Student.query.filter_by(id=request.form.get("student_id"),school_id=s.id).first_or_404()
        subject=Subject.query.filter_by(id=request.form.get("subject_id"),school_id=s.id).first_or_404()
        try:
            score=float(request.form.get("score")); out=float(request.form.get("out_of",100))
            if out<=0 or score<0 or score>out: raise ValueError()
            term=request.form.get("term"); year=int(request.form.get("year"))
            mark=Mark.query.filter_by(student_id=student.id,subject_id=subject.id,term=term,year=year).first()
            if not mark:
                mark=Mark(student_id=student.id,subject_id=subject.id,term=term,year=year); db.session.add(mark)
            mark.score=score; mark.out_of=out; mark.teacher_remark=request.form.get("remark")
            db.session.commit(); flash("Mark saved.", "success")
        except (ValueError, TypeError):
            db.session.rollback(); flash("Check the score, maximum mark and year.", "error")
        return redirect(url_for("marks"))
    learners=Student.query.filter_by(school_id=s.id).order_by(Student.name).all()
    subs=Subject.query.filter_by(school_id=s.id).order_by(Subject.level,Subject.name).all()
    recent=(db.session.query(Mark,Student,Subject).join(Student,Mark.student_id==Student.id).join(Subject,Mark.subject_id==Subject.id)
        .filter(Student.school_id==s.id).order_by(Mark.id.desc()).limit(40).all())
    return render_template("marks.html", students=learners, subjects=subs, recent=recent, now=datetime.utcnow())

@app.route("/reports")
@school_required
def reports():
    s=current_school()
    learners=Student.query.filter_by(school_id=s.id).order_by(Student.class_name,Student.name).all()
    return render_template("reports.html", students=learners)

@app.route("/report/<int:sid>")
@school_required
def report(sid):
    s=current_school()
    st=Student.query.filter_by(id=sid,school_id=s.id).first_or_404()
    term=request.args.get("term","Term 1"); year=request.args.get("year",str(datetime.utcnow().year))
    try: year=int(year)
    except: year=datetime.utcnow().year
    rows=(db.session.query(Mark,Subject).join(Subject,Mark.subject_id==Subject.id)
          .filter(Mark.student_id==st.id,Mark.term==term,Mark.year==year).order_by(Subject.name).all())
    total=sum(m.score for m,sub in rows); maximum=sum(m.out_of for m,sub in rows)
    average=(total/maximum*100) if maximum else 0
    return render_template("report.html", student=st, rows=rows, term=term, year=year,
        total=total, maximum=maximum, average=average, overall=grade(average,100)[0] if rows else "—")

@app.route("/admin/login", methods=["GET","POST"])
def admin_login():
    if request.method=="POST":
        user=os.environ.get("ADMIN_USERNAME","Busagwa")
        pw=os.environ.get("ADMIN_PASSWORD","112233")
        if request.form.get("username")==user and request.form.get("password")==pw:
            session.clear(); session["admin"]=True
            return redirect(url_for("admin_dashboard"))
        flash("Admin credentials not recognised.", "error")
    return render_template("admin_login.html")

@app.route("/admin")
@admin_required
def admin_dashboard():
    schools=School.query.order_by(School.created_at.desc()).all()
    return render_template("admin.html", schools=schools, student_count=Student.query.count())

@app.route("/admin/school/<int:sid>/toggle", methods=["POST"])
@admin_required
def toggle_school(sid):
    s=School.query.get_or_404(sid); s.active=not s.active; db.session.commit()
    flash(f"{s.name} account {'enabled' if s.active else 'blocked'}.", "success")
    return redirect(url_for("admin_dashboard"))

@app.route("/admin/logout")
def admin_logout():
    session.pop("admin",None); return redirect(url_for("home"))

@app.cli.command("init-db")
def init_db():
    db.create_all()
    print("Database tables created.")

with app.app_context():
    db.create_all()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
