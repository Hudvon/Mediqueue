from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from flask_mysqldb import MySQL
from flask_mail import Mail
from MySQLdb.cursors import DictCursor
from authlib.integrations.flask_client import OAuth
from functools import wraps
from datetime import date, datetime, timedelta
from config import Config
from notifications import (
    notify_appointment_booked, notify_status_change,
    notify_welcome, send_email, email_template,
)
from reminder_scheduler import start_scheduler
import hashlib
import secrets

app = Flask(__name__)
app.config.from_object(Config)
mysql = MySQL(app)
mail  = Mail(app)

# ===== GOOGLE OAUTH =====
oauth = OAuth(app)
google = oauth.register(
    name='google',
    client_id=Config.GOOGLE_CLIENT_ID,
    client_secret=Config.GOOGLE_CLIENT_SECRET,
    server_metadata_url=Config.GOOGLE_DISCOVERY_URL,
    client_kwargs={'scope': 'openid email profile'},
)

# ===== SCHEDULER =====
start_scheduler(app, mysql, mail)

# =================================================
# HELPERS
# =================================================
def hash_password(p):
    return hashlib.sha256(p.encode()).hexdigest()

def role_required(*roles):
    def decorator(f):
        @wraps(f)
        def wrapped(*args, **kwargs):
            if 'role' not in session:
                flash('Please log in to continue.', 'warning')
                return redirect(url_for('login'))
            if session['role'] not in roles:
                return "Access Denied", 403
            return f(*args, **kwargs)
        return wrapped
    return decorator

def get_patient_email(cursor, patient_name):
    cursor.execute("SELECT email FROM users WHERE name=%s AND role='patient' LIMIT 1", (patient_name,))
    r = cursor.fetchone()
    return r['email'] if r else None

def add_minutes_to_time(time_str, minutes):
    """Add minutes to a HH:MM time string, return HH:MM string."""
    try:
        if hasattr(time_str, 'seconds'):
            total = time_str.seconds // 60
            h, m = divmod(total + minutes, 60)
        else:
            parts = str(time_str).split(':')
            h = int(parts[0])
            m = int(parts[1]) + minutes
            h += m // 60
            m = m % 60
        return f"{h % 24:02d}:{m:02d}"
    except Exception:
        return None

def time_to_minutes(time_str):
    """Convert HH:MM to total minutes from midnight."""
    try:
        if hasattr(time_str, 'seconds'):
            return time_str.seconds // 60
        parts = str(time_str).split(':')
        return int(parts[0]) * 60 + int(parts[1])
    except Exception:
        return 0

# =================================================
# HOME
# =================================================
@app.route('/')
def index():
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT name, specialty FROM users WHERE role='doctor' ORDER BY name LIMIT 8")
    live_doctors = cursor.fetchall()
    return render_template('index.html', live_doctors=live_doctors)

# =================================================
# CLASH CHECK API
# =================================================
@app.route('/check-clash')
def check_clash():
    """Check if a doctor is already booked at a given date/time.
    Returns clash info and suggested alternative times."""
    doctor_id = request.args.get('doctor_id')
    date_str  = request.args.get('date')
    time_str  = request.args.get('time')

    if not all([doctor_id, date_str, time_str]):
        return jsonify({'clash': False})

    cursor = mysql.connection.cursor(DictCursor)

    # Get doctor's appointment duration
    cursor.execute("SELECT default_duration FROM users WHERE id=%s", (doctor_id,))
    doc = cursor.fetchone()
    duration = doc['default_duration'] if doc and doc['default_duration'] else 30

    # Get all appointments for this doctor on this date
    cursor.execute("""
        SELECT appointment_time, duration_minutes FROM appointments
        WHERE doctor_id=%s AND appointment_date=%s AND status NOT IN ('cancelled')
        ORDER BY appointment_time
    """, (doctor_id, date_str))
    booked = cursor.fetchall()

    requested_mins = time_to_minutes(time_str)

    # Check if requested time clashes with any existing appointment
    clash = False
    latest_end = 0

    for appt in booked:
        appt_start = time_to_minutes(appt['appointment_time'])
        appt_dur   = appt['duration_minutes'] or duration
        appt_end   = appt_start + appt_dur
        latest_end = max(latest_end, appt_end)

        # Clash if requested time falls within an existing appointment window
        if appt_start <= requested_mins < appt_end:
            clash = True

    if not clash:
        return jsonify({'clash': False})

    # Calculate when doctor will be free
    free_hour, free_min = divmod(latest_end, 60)
    free_at = f"{free_hour % 24:02d}:{free_min:02d}"

    # Generate 3 suggested times: free_at, free_at+30, free_at+60
    suggestions = []
    for extra in [0, 30, 60]:
        t_mins = latest_end + extra
        h, m   = divmod(t_mins, 60)
        suggestions.append(f"{h % 24:02d}:{m:02d}")

    # Format free_at nicely for display
    try:
        free_dt = datetime.strptime(free_at, '%H:%M')
        free_at_display = free_dt.strftime('%I:%M %p')
        suggestions_display = [datetime.strptime(s, '%H:%M').strftime('%I:%M %p') for s in suggestions]
        # Store raw values in hidden format for the time input
        suggestions_raw = suggestions
    except Exception:
        free_at_display = free_at
        suggestions_display = suggestions
        suggestions_raw = suggestions

    return jsonify({
        'clash': True,
        'free_at': free_at_display,
        'suggestions': suggestions_raw,  # HH:MM for input field
    })

# =================================================
# GOOGLE OAUTH
# =================================================
@app.route('/auth/google')
def google_login():
    return google.authorize_redirect(url_for('google_callback', _external=True))

@app.route('/auth/google/callback')
def google_callback():
    try:
        token     = google.authorize_access_token()
        user_info = token.get('userinfo')
        if not user_info:
            flash('Could not get user info from Google.', 'error')
            return redirect(url_for('login'))
        email = user_info['email']
        name  = user_info['name']
        cursor = mysql.connection.cursor(DictCursor)
        cursor.execute("SELECT * FROM users WHERE email=%s", (email,))
        user = cursor.fetchone()
        if user:
            session['user_id']   = user['id']
            session['user_name'] = user['name']
            session['role']      = user['role']
            flash(f"Welcome back, {user['name']}!", 'success')
        else:
            cursor.execute(
                "INSERT INTO users (name, email, password, role) VALUES (%s,%s,%s,'patient')",
                (name, email, hash_password(secrets.token_urlsafe(16)))
            )
            mysql.connection.commit()
            cursor.execute("SELECT * FROM users WHERE email=%s", (email,))
            user = cursor.fetchone()
            session['user_id']   = user['id']
            session['user_name'] = user['name']
            session['role']      = 'patient'
            notify_welcome(mail, name, email, role='patient')
            flash(f"Welcome to MediQueue, {name}! Your account has been created.", 'success')
        return redirect(url_for('dashboard'))
    except Exception as e:
        app.logger.error(f"Google OAuth error: {e}")
        flash('Google login failed. Please try again.', 'error')
        return redirect(url_for('login'))

# =================================================
# REGISTER / LOGIN / LOGOUT
# =================================================
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name     = request.form.get('name')
        email    = request.form.get('email')
        password = hash_password(request.form.get('password'))
        cursor = mysql.connection.cursor(DictCursor)
        cursor.execute("SELECT id FROM users WHERE email=%s", (email,))
        if cursor.fetchone():
            flash('An account with that email already exists.', 'error')
            return redirect(url_for('register'))
        cursor.execute("INSERT INTO users (name, email, password, role) VALUES (%s,%s,%s,'patient')", (name, email, password))
        mysql.connection.commit()
        notify_welcome(mail, name, email, role='patient')
        flash('Account created successfully! Please log in.', 'success')
        return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email    = request.form.get('email')
        password = hash_password(request.form.get('password'))
        cursor = mysql.connection.cursor(DictCursor)
        cursor.execute("SELECT * FROM users WHERE email=%s", (email,))
        user = cursor.fetchone()
        if user and user['password'] == password:
            session['user_id']   = user['id']
            session['user_name'] = user['name']
            session['role']      = user['role']
            flash(f"Welcome back, {user['name']}!", 'success')
            return redirect(url_for('dashboard'))
        flash('Invalid email or password. Please try again.', 'error')
        return redirect(url_for('login'))
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out successfully.', 'info')
    return redirect(url_for('index'))

# =================================================
# CHANGE PASSWORD
# =================================================
@app.route('/change-password', methods=['GET', 'POST'])
def change_password():
    if 'user_id' not in session:
        flash('Please log in to continue.', 'warning')
        return redirect(url_for('login'))
    if request.method == 'POST':
        current = hash_password(request.form.get('current_password'))
        new_pw  = request.form.get('new_password')
        confirm = request.form.get('confirm_password')
        cursor = mysql.connection.cursor(DictCursor)
        cursor.execute("SELECT password FROM users WHERE id=%s", (session['user_id'],))
        user = cursor.fetchone()
        if not user or user['password'] != current:
            flash('Current password is incorrect.', 'error')
            return redirect(url_for('change_password'))
        if new_pw != confirm:
            flash('New passwords do not match.', 'error')
            return redirect(url_for('change_password'))
        if len(new_pw) < 8:
            flash('Password must be at least 8 characters.', 'error')
            return redirect(url_for('change_password'))
        cursor.execute("UPDATE users SET password=%s WHERE id=%s", (hash_password(new_pw), session['user_id']))
        mysql.connection.commit()
        flash('Password changed successfully!', 'success')
        return redirect(url_for('dashboard'))
    return render_template('change_password.html')

# =================================================
# FORGOT / RESET PASSWORD
# =================================================
@app.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        email  = request.form.get('email')
        cursor = mysql.connection.cursor(DictCursor)
        cursor.execute("SELECT id, name FROM users WHERE email=%s", (email,))
        user = cursor.fetchone()
        if user:
            token  = secrets.token_urlsafe(32)
            expiry = datetime.now() + timedelta(hours=1)
            cursor.execute("UPDATE users SET reset_token=%s, token_expiry=%s WHERE email=%s", (token, expiry, email))
            mysql.connection.commit()
            reset_link = url_for('reset_password', token=token, _external=True)
            success = send_email(mail, 'Reset Your MediQueue Password', [email],
                email_template(title='Password Reset Request', name=user['name'],
                    body_html="<p style='font-size:14px;color:#555;line-height:1.7;'>Click below to reset your password. Link expires in <strong>1 hour</strong>.</p>",
                    btn_label='Reset My Password', btn_url=reset_link))
            flash('Reset instructions sent to your email.' if success else 'Could not send email.', 'success' if success else 'error')
        else:
            flash('If that email is registered, reset instructions have been sent.', 'info')
        return redirect(url_for('forgot_password'))
    return render_template('forgot_password.html')

@app.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT id, name FROM users WHERE reset_token=%s AND token_expiry > %s", (token, datetime.now()))
    user = cursor.fetchone()
    if not user:
        flash('This reset link is invalid or has expired.', 'error')
        return redirect(url_for('forgot_password'))
    if request.method == 'POST':
        new_pw  = request.form.get('password')
        confirm = request.form.get('confirm_password')
        if new_pw != confirm:
            flash('Passwords do not match.', 'error')
            return redirect(url_for('reset_password', token=token))
        cursor.execute("UPDATE users SET password=%s, reset_token=NULL, token_expiry=NULL WHERE id=%s", (hash_password(new_pw), user['id']))
        mysql.connection.commit()
        flash('Password updated successfully! Please log in.', 'success')
        return redirect(url_for('login'))
    return render_template('reset_password.html', token=token)

# =================================================
# DASHBOARD ROUTER
# =================================================
@app.route('/dashboard')
def dashboard():
    role = session.get('role')
    routes = {
        'admin': 'admin_dashboard', 'doctor': 'doctor_dashboard',
        'nurse': 'nurse_dashboard', 'receptionist': 'reception_dashboard',
        'pharmacist': 'pharmacist_dashboard', 'accountant': 'accountant_dashboard',
        'patient': 'patient_dashboard',
    }
    if role in routes:
        return redirect(url_for(routes[role]))
    flash('Please log in to continue.', 'warning')
    return redirect(url_for('login'))

# =================================================
# ADMIN
# =================================================
@app.route('/admin')
@role_required('admin')
def admin_dashboard():
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT COUNT(*) as c FROM users"); tu = cursor.fetchone()['c']
    cursor.execute("SELECT COUNT(*) as c FROM users WHERE role='doctor'"); td = cursor.fetchone()['c']
    cursor.execute("SELECT COUNT(*) as c FROM appointments"); ta = cursor.fetchone()['c']
    cursor.execute("SELECT COUNT(*) as c FROM prescriptions WHERE status='pending'"); pp = cursor.fetchone()['c']
    return render_template('admin_dashboard.html', stats={'total_users': tu, 'total_doctors': td, 'total_appointments': ta, 'pending_prescriptions': pp})

@app.route('/admin/users')
@role_required('admin')
def admin_users():
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT * FROM users ORDER BY role, name")
    return render_template('admin_users.html', users=cursor.fetchall())

@app.route('/admin/delete-user/<int:user_id>', methods=['POST'])
@role_required('admin')
def delete_user(user_id):
    if user_id == session['user_id']:
        flash('You cannot delete your own account.', 'error')
        return redirect(url_for('admin_users'))
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT name, role FROM users WHERE id=%s", (user_id,))
    user = cursor.fetchone()
    if not user:
        flash('User not found.', 'error')
        return redirect(url_for('admin_users'))
    cursor.execute("""
        SELECT id FROM appointments
        WHERE (doctor_id=%s OR patient_name=(SELECT name FROM users WHERE id=%s))
        AND appointment_date >= CURDATE()
    """, (user_id, user_id))
    appt_ids = [row['id'] for row in cursor.fetchall()]
    if appt_ids:
        fmt = ','.join(['%s'] * len(appt_ids))
        cursor.execute(f"DELETE FROM billing WHERE appointment_id IN ({fmt})", appt_ids)
        cursor.execute(f"DELETE FROM prescriptions WHERE appointment_id IN ({fmt})", appt_ids)
        cursor.execute(f"DELETE FROM appointments WHERE id IN ({fmt})", appt_ids)
    cursor.execute("DELETE FROM users WHERE id=%s", (user_id,))
    mysql.connection.commit()
    flash(f"{user['name']} ({user['role'].capitalize()}) has been removed.", 'success')
    return redirect(url_for('admin_users'))

@app.route('/admin/appointments')
@role_required('admin', 'receptionist')
def admin_appointments():
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT a.*, u.name AS doctor_name FROM appointments a JOIN users u ON a.doctor_id=u.id ORDER BY a.appointment_date DESC, a.appointment_time DESC")
    return render_template('admin_appointments.html', appointments=cursor.fetchall())

@app.route('/admin/billing')
@role_required('admin', 'accountant')
def admin_billing():
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT * FROM billing ORDER BY created_at DESC")
    return render_template('admin_billing.html', bills=cursor.fetchall())

@app.route('/admin/prescriptions')
@role_required('admin')
def admin_prescriptions():
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT p.*, u.name AS doctor_name FROM prescriptions p JOIN users u ON p.doctor_id=u.id ORDER BY p.created_at DESC")
    return render_template('admin_prescriptions.html', prescriptions=cursor.fetchall())

# =================================================
# ADD STAFF
# =================================================
@app.route('/add-doctor', methods=['GET', 'POST'])
@role_required('admin')
def add_doctor():
    if request.method == 'POST':
        name     = request.form.get('name')
        email    = request.form.get('email')
        password = request.form.get('password')
        role     = request.form.get('role', 'doctor')
        specialty = request.form.get('specialty', '')
        duration  = request.form.get('duration', 30)

        if role not in ['doctor', 'nurse', 'receptionist', 'pharmacist', 'accountant']:
            flash('Invalid role selected.', 'error')
            return redirect(url_for('add_doctor'))
        cursor = mysql.connection.cursor(DictCursor)
        cursor.execute("SELECT id FROM users WHERE email=%s", (email,))
        if cursor.fetchone():
            flash('A user with that email already exists.', 'error')
            return redirect(url_for('add_doctor'))
        cursor.execute(
            "INSERT INTO users (name, email, password, role, specialty, default_duration) VALUES (%s,%s,%s,%s,%s,%s)",
            (name, email, hash_password(password), role, specialty if role == 'doctor' else None, duration if role == 'doctor' else None)
        )
        mysql.connection.commit()
        notify_welcome(mail, name, email, role=role, password=password)
        flash(f'{role.capitalize()} added successfully! Welcome email sent.', 'success')
        return redirect(url_for('admin_dashboard'))
    return render_template('add_doctor.html')

# =================================================
# DOCTOR
# =================================================
@app.route('/doctor')
@role_required('doctor')
def doctor_dashboard():
    today = date.today()
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT COUNT(*) as c FROM appointments WHERE doctor_id=%s AND appointment_date=%s", (session['user_id'], today))
    t = cursor.fetchone()['c']
    cursor.execute("SELECT COUNT(*) as c FROM appointments WHERE doctor_id=%s AND status='completed'", (session['user_id'],))
    c = cursor.fetchone()['c']
    cursor.execute("SELECT COUNT(*) as c FROM prescriptions WHERE doctor_id=%s AND status='pending'", (session['user_id'],))
    p = cursor.fetchone()['c']
    return render_template('doctor_dashboard.html', stats={'today_appointments': t, 'completed': c, 'prescriptions': p})

@app.route('/doctor/profile', methods=['GET', 'POST'])
@role_required('doctor')
def doctor_profile():
    cursor = mysql.connection.cursor(DictCursor)
    if request.method == 'POST':
        specialty = request.form.get('specialty')
        bio       = request.form.get('bio')
        duration  = request.form.get('duration', 30)
        cursor.execute(
            "UPDATE users SET specialty=%s, bio=%s, default_duration=%s WHERE id=%s",
            (specialty, bio, duration, session['user_id'])
        )
        mysql.connection.commit()
        flash('Profile updated successfully!', 'success')
        return redirect(url_for('doctor_profile'))
    cursor.execute("SELECT * FROM users WHERE id=%s", (session['user_id'],))
    doctor = cursor.fetchone()
    return render_template('doctor_profile.html', doctor=doctor)

@app.route('/doctor/appointments')
@role_required('doctor')
def doctor_appointments():
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT * FROM appointments WHERE doctor_id=%s ORDER BY appointment_date, appointment_time", (session['user_id'],))
    return render_template('doctor_appointments.html', appointments=cursor.fetchall())

@app.route('/doctor/prescriptions', methods=['GET', 'POST'])
@role_required('doctor')
def doctor_prescriptions():
    cursor = mysql.connection.cursor(DictCursor)
    if request.method == 'POST':
        appt_id = request.form.get('appointment_id')
        patient_name = request.form.get('patient_name')
        medication   = request.form.get('medication')
        dosage       = request.form.get('dosage')
        instructions = request.form.get('instructions')
        cursor.execute("INSERT INTO prescriptions (appointment_id, doctor_id, patient_name, medication, dosage, instructions) VALUES (%s,%s,%s,%s,%s,%s)",
                       (appt_id, session['user_id'], patient_name, medication, dosage, instructions))
        cursor.execute("INSERT INTO billing (appointment_id, patient_name, amount, description) VALUES (%s,%s,%s,%s)",
                       (appt_id, patient_name, 0.00, 'Consultation + Prescription'))
        mysql.connection.commit()
        flash('Prescription written successfully!', 'success')
        return redirect(url_for('doctor_prescriptions'))
    cursor.execute("SELECT * FROM prescriptions WHERE doctor_id=%s ORDER BY created_at DESC", (session['user_id'],))
    prescriptions = cursor.fetchall()
    cursor.execute("SELECT id, patient_name FROM appointments WHERE doctor_id=%s AND status='confirmed'", (session['user_id'],))
    appointments = cursor.fetchall()
    return render_template('doctor_prescriptions.html', prescriptions=prescriptions, appointments=appointments)

@app.route('/doctor/notes')
@role_required('doctor')
def doctor_notes():
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT * FROM appointments WHERE doctor_id=%s ORDER BY appointment_date DESC", (session['user_id'],))
    return render_template('doctor_notes.html', appointments=cursor.fetchall())

@app.route('/update-notes/<int:id>', methods=['POST'])
@role_required('doctor')
def update_notes(id):
    cursor = mysql.connection.cursor()
    cursor.execute("UPDATE appointments SET notes=%s WHERE id=%s", (request.form.get('notes'), id))
    mysql.connection.commit()
    flash('Notes saved successfully.', 'success')
    return redirect(url_for('doctor_notes'))

# =================================================
# NURSE
# =================================================
@app.route('/nurse')
@role_required('nurse')
def nurse_dashboard():
    today = date.today()
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT COUNT(*) as c FROM appointments WHERE appointment_date=%s", (today,))
    tc = cursor.fetchone()['c']
    cursor.execute("SELECT COUNT(*) as c FROM appointments WHERE status='pending'")
    p = cursor.fetchone()['c']
    cursor.execute("SELECT COUNT(*) as c FROM appointments WHERE status='completed' AND appointment_date=%s", (today,))
    c = cursor.fetchone()['c']
    return render_template('nurse_dashboard.html', stats={'today': tc, 'pending': p, 'completed': c})

@app.route('/nurse/appointments')
@role_required('nurse')
def nurse_appointments():
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT a.*, u.name AS doctor_name FROM appointments a JOIN users u ON a.doctor_id=u.id ORDER BY a.appointment_date, a.appointment_time")
    return render_template('nurse_appointments.html', appointments=cursor.fetchall())

# =================================================
# RECEPTIONIST
# =================================================
@app.route('/reception')
@role_required('receptionist')
def reception_dashboard():
    today = date.today()
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT COUNT(*) as c FROM appointments WHERE appointment_date=%s", (today,))
    tc = cursor.fetchone()['c']
    cursor.execute("SELECT COUNT(*) as c FROM appointments WHERE status='pending'")
    p = cursor.fetchone()['c']
    cursor.execute("SELECT COUNT(*) as c FROM appointments WHERE status='confirmed' AND appointment_date=%s", (today,))
    c = cursor.fetchone()['c']
    return render_template('reception_dashboard.html', stats={'today': tc, 'pending': p, 'confirmed': c})

# =================================================
# PHARMACIST
# =================================================
@app.route('/pharmacist')
@role_required('pharmacist')
def pharmacist_dashboard():
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT COUNT(*) as c FROM prescriptions WHERE status='pending'")
    p = cursor.fetchone()['c']
    cursor.execute("SELECT COUNT(*) as c FROM prescriptions WHERE status='dispensed'")
    d = cursor.fetchone()['c']
    return render_template('pharmacist_dashboard.html', stats={'pending': p, 'dispensed': d})

@app.route('/pharmacist/prescriptions')
@role_required('pharmacist')
def pharmacist_prescriptions():
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT p.*, u.name AS doctor_name FROM prescriptions p JOIN users u ON p.doctor_id=u.id ORDER BY p.created_at DESC")
    return render_template('pharmacist_prescriptions.html', prescriptions=cursor.fetchall())

@app.route('/pharmacist/dispense/<int:id>')
@role_required('pharmacist')
def dispense_prescription(id):
    cursor = mysql.connection.cursor()
    cursor.execute("UPDATE prescriptions SET status='dispensed' WHERE id=%s", (id,))
    mysql.connection.commit()
    flash('Prescription marked as dispensed.', 'success')
    return redirect(url_for('pharmacist_prescriptions'))

# =================================================
# ACCOUNTANT
# =================================================
@app.route('/accountant')
@role_required('accountant')
def accountant_dashboard():
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT COUNT(*) as c FROM billing WHERE status='unpaid'")
    u = cursor.fetchone()['c']
    cursor.execute("SELECT COALESCE(SUM(amount),0) as total FROM billing WHERE status='paid'")
    pt = cursor.fetchone()['total']
    cursor.execute("SELECT COUNT(*) as c FROM billing WHERE status='waived'")
    w = cursor.fetchone()['c']
    return render_template('accountant_dashboard.html', stats={'unpaid': u, 'paid_total': pt, 'waived': w})

@app.route('/accountant/billing')
@role_required('accountant', 'admin')
def accountant_billing():
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT * FROM billing ORDER BY created_at DESC")
    return render_template('accountant_billing.html', bills=cursor.fetchall())

@app.route('/billing/update/<int:id>/<status>')
@role_required('accountant', 'admin')
def update_billing(id, status):
    if status not in ['paid', 'unpaid', 'waived']:
        return "Invalid status", 400
    cursor = mysql.connection.cursor()
    cursor.execute("UPDATE billing SET status=%s WHERE id=%s", (status, id))
    mysql.connection.commit()
    flash(f'Bill marked as {status}.', 'success')
    return redirect(request.referrer or url_for('accountant_billing'))

@app.route('/billing/update-amount/<int:id>', methods=['POST'])
@role_required('accountant', 'admin')
def update_bill_amount(id):
    try:
        amount = float(request.form.get('amount', 0))
        if amount < 0: raise ValueError
    except ValueError:
        flash('Invalid amount entered.', 'error')
        return redirect(request.referrer or url_for('accountant_billing'))
    cursor = mysql.connection.cursor()
    cursor.execute("UPDATE billing SET amount=%s WHERE id=%s", (amount, id))
    mysql.connection.commit()
    flash(f'Bill updated to KSh {amount:,.2f}.', 'success')
    return redirect(request.referrer or url_for('accountant_billing'))

# =================================================
# PATIENT
# =================================================
@app.route('/patient')
@role_required('patient')
def patient_dashboard():
    return render_template('dashboard.html')

@app.route('/patient/appointments')
@role_required('patient')
def patient_appointments():
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT a.*, u.name AS doctor_name FROM appointments a JOIN users u ON a.doctor_id=u.id WHERE a.patient_name=%s ORDER BY a.appointment_date DESC", (session['user_name'],))
    return render_template('patient_appointments.html', appointments=cursor.fetchall())

@app.route('/patient/prescriptions')
@role_required('patient')
def patient_prescriptions():
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT * FROM prescriptions WHERE patient_name=%s ORDER BY created_at DESC", (session['user_name'],))
    return render_template('patient_prescriptions.html', prescriptions=cursor.fetchall())

# =================================================
# BOOK APPOINTMENT
# =================================================
def get_doctors(cursor):
    cursor.execute("SELECT id, name, specialty, bio, default_duration FROM users WHERE role='doctor' ORDER BY name")
    return cursor.fetchall()

@app.route('/book', methods=['GET', 'POST'])
@role_required('admin', 'receptionist')
def book():
    cursor = mysql.connection.cursor(DictCursor)
    doctors = get_doctors(cursor)
    if request.method == 'POST':
        patient_name  = request.form.get('patient_name')
        patient_phone = request.form.get('patient_phone')
        doctor_id     = request.form.get('doctor_id')
        appt_date     = request.form.get('date')
        appt_time     = request.form.get('time')
        cursor.execute("SELECT default_duration FROM users WHERE id=%s", (doctor_id,))
        dur = cursor.fetchone()
        duration = dur['default_duration'] if dur and dur['default_duration'] else 30
        cursor.execute(
            "INSERT INTO appointments (patient_name, patient_phone, doctor_id, appointment_date, appointment_time, status, duration_minutes) VALUES (%s,%s,%s,%s,%s,'pending',%s)",
            (patient_name, patient_phone, doctor_id, appt_date, appt_time, duration)
        )
        mysql.connection.commit()
        cursor.execute("SELECT name FROM users WHERE id=%s", (doctor_id,))
        doctor = cursor.fetchone()
        notify_appointment_booked(mail=mail, patient_name=patient_name,
            patient_email=get_patient_email(cursor, patient_name),
            doctor_name=doctor['name'] if doctor else 'your doctor',
            appt_date=appt_date, appt_time=appt_time)
        flash('Appointment booked! Confirmation sent to patient.', 'success')
        return redirect(url_for('reception_dashboard'))
    return render_template('book_appointment.html', doctors=doctors, today=date.today().isoformat())

@app.route('/book-appointment', methods=['GET', 'POST'])
@role_required('patient')
def book_appointment():
    cursor = mysql.connection.cursor(DictCursor)
    doctors = get_doctors(cursor)
    if request.method == 'POST':
        patient_phone = request.form.get('patient_phone')
        doctor_id     = request.form.get('doctor_id')
        appt_date     = request.form.get('date')
        appt_time     = request.form.get('time')
        cursor.execute("SELECT default_duration FROM users WHERE id=%s", (doctor_id,))
        dur = cursor.fetchone()
        duration = dur['default_duration'] if dur and dur['default_duration'] else 30
        cursor.execute(
            "INSERT INTO appointments (patient_name, patient_phone, doctor_id, appointment_date, appointment_time, status, duration_minutes) VALUES (%s,%s,%s,%s,%s,'pending',%s)",
            (session['user_name'], patient_phone, doctor_id, appt_date, appt_time, duration)
        )
        mysql.connection.commit()
        cursor.execute("SELECT name FROM users WHERE id=%s", (doctor_id,))
        doctor = cursor.fetchone()
        cursor.execute("SELECT email FROM users WHERE id=%s", (session['user_id'],))
        patient_email = cursor.fetchone()['email']
        notify_appointment_booked(mail=mail, patient_name=session['user_name'],
            patient_email=patient_email,
            doctor_name=doctor['name'] if doctor else 'your doctor',
            appt_date=appt_date, appt_time=appt_time)
        flash('Appointment booked! Check your email for confirmation.', 'success')
        return redirect(url_for('patient_dashboard'))
    return render_template('book_appointment.html', doctors=doctors, today=date.today().isoformat())

# =================================================
# UPDATE APPOINTMENT STATUS
# =================================================
@app.route('/update/<int:id>/<status>')
@role_required('doctor', 'nurse', 'admin', 'receptionist')
def update_status(id, status):
    if status not in ['completed', 'cancelled', 'confirmed', 'pending']:
        return "Invalid status", 400
    cursor = mysql.connection.cursor(DictCursor)
    cursor.execute("SELECT a.*, u.name AS doctor_name FROM appointments a JOIN users u ON a.doctor_id=u.id WHERE a.id=%s", (id,))
    appt = cursor.fetchone()
    cursor.execute("UPDATE appointments SET status=%s WHERE id=%s", (status, id))
    mysql.connection.commit()
    if appt and status in ['confirmed', 'cancelled', 'completed']:
        notify_status_change(mail=mail, patient_name=appt['patient_name'],
            patient_email=get_patient_email(cursor, appt['patient_name']),
            doctor_name=appt['doctor_name'],
            appt_date=appt['appointment_date'], appt_time=appt['appointment_time'],
            new_status=status)
    flash(f'Appointment marked as {status}.', 'success')
    return redirect(request.referrer or url_for('dashboard'))

# =================================================
if __name__ == '__main__':
    app.run(debug=True)
