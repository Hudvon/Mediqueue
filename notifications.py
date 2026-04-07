"""
notifications.py
Handles all email notifications for MediQueue.
- Appointment confirmation
- 24hr reminder
- Status change alerts
- Welcome emails
"""

from flask_mail import Message


# =================================================
# EMAIL TEMPLATE
# =================================================
def email_template(title, name, body_html, btn_label=None, btn_url=None):
    btn = ""
    if btn_label and btn_url:
        btn = f"""
        <a href="{btn_url}" style="display:inline-block;margin:24px 0;padding:13px 32px;
           background:#1a6b3c;color:white;border-radius:8px;text-decoration:none;
           font-weight:600;font-size:15px;">{btn_label}</a>"""
    return f"""
    <div style="font-family:Arial,sans-serif;max-width:520px;margin:auto;padding:32px;
                border:1px solid #e0ede6;border-radius:12px;">
        <div style="display:flex;align-items:center;gap:12px;margin-bottom:24px;">
            <div style="background:#1a6b3c;width:40px;height:40px;border-radius:8px;
                        display:flex;align-items:center;justify-content:center;
                        color:white;font-size:18px;font-weight:700;">N</div>
            <div>
                <div style="font-size:16px;font-weight:700;color:#1a6b3c;">Nairobi Hospital</div>
                <div style="font-size:12px;color:#999;">MediQueue System</div>
            </div>
        </div>
        <h3 style="color:#1a3a5c;font-size:20px;margin-bottom:8px;">{title}</h3>
        <p style="font-size:15px;color:#333;margin-bottom:4px;">Hi {name},</p>
        {body_html}
        {btn}
        <hr style="border:none;border-top:1px solid #e0ede6;margin:28px 0;">
        <p style="font-size:12px;color:#bbb;">
            Nairobi Hospital MediQueue · Argwings Kodhek Rd, Nairobi, Kenya<br>
            📞 +254 20 284 5000 · 🌐 nairobihospital.org
        </p>
    </div>"""


# =================================================
# SEND EMAIL HELPER
# =================================================
def send_email(mail, subject, recipients, html_body):
    """Send email. Returns True on success, False on failure."""
    try:
        msg = Message(subject=subject, recipients=recipients)
        msg.html = html_body
        mail.send(msg)
        return True
    except Exception as e:
        print(f"[EMAIL ERROR] {e}")
        return False


# =================================================
# APPOINTMENT CONFIRMATION
# =================================================
def notify_appointment_booked(mail, patient_name, patient_email,
                               doctor_name, appt_date, appt_time):
    """Send confirmation email when appointment is booked."""
    if not patient_email:
        return

    formatted_date = appt_date.strftime('%A, %d %B %Y') if hasattr(appt_date, 'strftime') else str(appt_date)
    formatted_time = appt_time.strftime('%I:%M %p') if hasattr(appt_time, 'strftime') else str(appt_time)

    send_email(
        mail,
        subject='Appointment Confirmed – Nairobi Hospital MediQueue',
        recipients=[patient_email],
        html_body=email_template(
            title='Appointment Confirmed ✅',
            name=patient_name,
            body_html=f"""
            <p style="font-size:14px;color:#555;line-height:1.7;">
                Your appointment at Nairobi Hospital has been booked successfully.
                Here are your details:
            </p>
            <div style="background:#f0fdf4;border-left:4px solid #1a6b3c;border-radius:8px;
                        padding:20px 24px;margin:20px 0;">
                <table style="font-size:14px;color:#333;border-collapse:collapse;width:100%;">
                    <tr><td style="padding:6px 16px 6px 0;color:#666;width:40%;">Doctor</td>
                        <td><strong>Dr. {doctor_name}</strong></td></tr>
                    <tr><td style="padding:6px 16px 6px 0;color:#666;">Date</td>
                        <td><strong>{formatted_date}</strong></td></tr>
                    <tr><td style="padding:6px 16px 6px 0;color:#666;">Time</td>
                        <td><strong>{formatted_time}</strong></td></tr>
                    <tr><td style="padding:6px 16px 6px 0;color:#666;">Location</td>
                        <td><strong>Nairobi Hospital, Argwings Kodhek Rd</strong></td></tr>
                </table>
            </div>
            <p style="font-size:13px;color:#888;line-height:1.7;">
                Please arrive 10 minutes early. Bring your national ID and any previous medical records.
                You will receive a reminder 24 hours before your appointment.
            </p>""",
            btn_label='View My Appointments',
            btn_url='http://127.0.0.1:5000/patient/appointments'
        )
    )


# =================================================
# APPOINTMENT REMINDER (24 HRS BEFORE)
# =================================================
def notify_appointment_reminder(mail, patient_name, patient_email,
                                 doctor_name, appt_date, appt_time):
    """Send 24-hour reminder email."""
    if not patient_email:
        return

    formatted_date = appt_date.strftime('%A, %d %B %Y') if hasattr(appt_date, 'strftime') else str(appt_date)
    formatted_time = appt_time.strftime('%I:%M %p') if hasattr(appt_time, 'strftime') else str(appt_time)

    send_email(
        mail,
        subject='Reminder: Your Appointment Tomorrow – Nairobi Hospital',
        recipients=[patient_email],
        html_body=email_template(
            title='Appointment Reminder ⏰',
            name=patient_name,
            body_html=f"""
            <p style="font-size:14px;color:#555;line-height:1.7;">
                This is a friendly reminder that you have an appointment at Nairobi Hospital
                <strong>tomorrow</strong>. Here are your details:
            </p>
            <div style="background:#fef9e7;border-left:4px solid #f59e0b;border-radius:8px;
                        padding:20px 24px;margin:20px 0;">
                <table style="font-size:14px;color:#333;border-collapse:collapse;width:100%;">
                    <tr><td style="padding:6px 16px 6px 0;color:#666;width:40%;">Doctor</td>
                        <td><strong>Dr. {doctor_name}</strong></td></tr>
                    <tr><td style="padding:6px 16px 6px 0;color:#666;">Date</td>
                        <td><strong>{formatted_date}</strong></td></tr>
                    <tr><td style="padding:6px 16px 6px 0;color:#666;">Time</td>
                        <td><strong>{formatted_time}</strong></td></tr>
                    <tr><td style="padding:6px 16px 6px 0;color:#666;">Location</td>
                        <td><strong>Nairobi Hospital, Argwings Kodhek Rd</strong></td></tr>
                </table>
            </div>
            <p style="font-size:13px;color:#888;line-height:1.7;">
                Please arrive 10 minutes early and bring your national ID and any previous medical records.
                To cancel or reschedule, call us at <strong>+254 20 284 5000</strong>.
            </p>""",
            btn_label='View My Appointments',
            btn_url='http://127.0.0.1:5000/patient/appointments'
        )
    )


# =================================================
# STATUS CHANGE NOTIFICATION
# =================================================
def notify_status_change(mail, patient_name, patient_email,
                          doctor_name, appt_date, appt_time, new_status):
    """Notify patient when appointment status changes."""
    if not patient_email:
        return

    formatted_date = appt_date.strftime('%A, %d %B %Y') if hasattr(appt_date, 'strftime') else str(appt_date)
    formatted_time = appt_time.strftime('%I:%M %p') if hasattr(appt_time, 'strftime') else str(appt_time)

    status_config = {
        'confirmed': {
            'title':   'Appointment Confirmed ✅',
            'color':   '#1a6b3c',
            'bg':      '#f0fdf4',
            'msg':     'Your appointment has been <strong>confirmed</strong> by the doctor.',
            'subject': 'Appointment Confirmed – Nairobi Hospital',
        },
        'cancelled': {
            'title':   'Appointment Cancelled ❌',
            'color':   '#dc2626',
            'bg':      '#fef2f2',
            'msg':     'Unfortunately your appointment has been <strong>cancelled</strong>. Please call us to reschedule.',
            'subject': 'Appointment Cancelled – Nairobi Hospital',
        },
        'completed': {
            'title':   'Appointment Completed 🎉',
            'color':   '#1a6b3c',
            'bg':      '#f0fdf4',
            'msg':     'Your appointment has been marked as <strong>completed</strong>. We hope you received great care!',
            'subject': 'Appointment Completed – Nairobi Hospital',
        },
    }

    cfg = status_config.get(new_status)
    if not cfg:
        return

    send_email(
        mail,
        subject=cfg['subject'],
        recipients=[patient_email],
        html_body=email_template(
            title=cfg['title'],
            name=patient_name,
            body_html=f"""
            <p style="font-size:14px;color:#555;line-height:1.7;">{cfg['msg']}</p>
            <div style="background:{cfg['bg']};border-left:4px solid {cfg['color']};border-radius:8px;
                        padding:20px 24px;margin:20px 0;">
                <table style="font-size:14px;color:#333;border-collapse:collapse;width:100%;">
                    <tr><td style="padding:6px 16px 6px 0;color:#666;width:40%;">Doctor</td>
                        <td><strong>Dr. {doctor_name}</strong></td></tr>
                    <tr><td style="padding:6px 16px 6px 0;color:#666;">Date</td>
                        <td><strong>{formatted_date}</strong></td></tr>
                    <tr><td style="padding:6px 16px 6px 0;color:#666;">Time</td>
                        <td><strong>{formatted_time}</strong></td></tr>
                </table>
            </div>
            <p style="font-size:13px;color:#888;">
                Questions? Call us at <strong>+254 20 284 5000</strong> or
                visit Argwings Kodhek Rd, Nairobi.
            </p>"""
        )
    )


# =================================================
# WELCOME EMAIL
# =================================================
def notify_welcome(mail, name, email, role='patient', password=None):
    """Send welcome email to new user."""
    if role == 'patient':
        body = """
        <p style="font-size:14px;color:#555;line-height:1.7;">
            Your patient account has been created successfully.
            You can now log in and book appointments with our specialist doctors.
        </p>"""
        btn_label = 'Book Your First Appointment'
        btn_url   = 'http://127.0.0.1:5000/login'
    else:
        body = f"""
        <p style="font-size:14px;color:#555;line-height:1.7;">
            Your staff account has been created on the MediQueue system.
        </p>
        <div style="background:#f0fdf4;border-left:4px solid #1a6b3c;border-radius:8px;
                    padding:16px 20px;margin:16px 0;font-size:14px;color:#333;">
            <strong>Role:</strong> {role.capitalize()}<br>
            <strong>Email:</strong> {email}<br>
            {"<strong>Password:</strong> " + password + " <span style='color:#dc2626;font-size:12px;'>(change after first login)</span>" if password else ""}
        </div>"""
        btn_label = 'Log In Now'
        btn_url   = 'http://127.0.0.1:5000/login'

    send_email(
        mail,
        subject='Welcome to MediQueue – Nairobi Hospital',
        recipients=[email],
        html_body=email_template(
            title='Welcome to MediQueue!',
            name=name,
            body_html=body,
            btn_label=btn_label,
            btn_url=btn_url
        )
    )
