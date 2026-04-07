"""
reminder_scheduler.py
Background scheduler — sends 24-hour appointment reminder emails daily at 9 AM.
"""

from apscheduler.schedulers.background import BackgroundScheduler
from datetime import date, timedelta
from MySQLdb.cursors import DictCursor


def send_reminders(app, mysql, mail):
    """Find appointments tomorrow and send reminder emails."""
    from notifications import notify_appointment_reminder

    with app.app_context():
        try:
            tomorrow = date.today() + timedelta(days=1)
            cursor   = mysql.connection.cursor(DictCursor)
            cursor.execute("""
                SELECT
                    a.patient_name,
                    a.appointment_date,
                    a.appointment_time,
                    u.name   AS doctor_name,
                    us.email AS patient_email
                FROM appointments a
                JOIN users u  ON a.doctor_id = u.id
                LEFT JOIN users us ON us.name = a.patient_name AND us.role = 'patient'
                WHERE a.appointment_date = %s
                AND   a.status IN ('pending', 'confirmed')
            """, (tomorrow,))

            appointments = cursor.fetchall()
            for appt in appointments:
                notify_appointment_reminder(
                    mail=mail,
                    patient_name=appt['patient_name'],
                    patient_email=appt['patient_email'],
                    doctor_name=appt['doctor_name'],
                    appt_date=appt['appointment_date'],
                    appt_time=appt['appointment_time'],
                )
                print(f"[REMINDER] Sent to {appt['patient_name']} for {appt['appointment_date']}")

        except Exception as e:
            print(f"[SCHEDULER ERROR] {e}")


def start_scheduler(app, mysql, mail):
    """Start background scheduler — runs at 9 AM every day."""
    scheduler = BackgroundScheduler()
    scheduler.add_job(
        func=lambda: send_reminders(app, mysql, mail),
        trigger='cron',
        hour=9,
        minute=0,
        id='daily_reminders',
        replace_existing=True
    )
    scheduler.start()
    print("[SCHEDULER] Daily reminder emails scheduled at 9:00 AM.")
    return scheduler
