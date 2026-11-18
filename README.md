# CampusConnect — College Minor Project

CampusConnect is a Flask-based campus information portal with separate Student and Admin areas. It uses SQLite for persistent storage and Jinja templates, CSS and JavaScript for the interface.

## Included modules

### Student
- Student registration and login
- Dashboard with attendance, assignments, notices and active complaint summaries
- Profile viewing and contact-detail updates
- Subject-wise attendance view
- Assignment listing and submission
- Library book catalogue and personal loan information
- Complaint registration, ticket history, status tracking and administrator remarks
- Public notices and campus events

### Administrator
- Admin dashboard and student directory
- Add and remove student accounts
- Publish, edit and delete notices
- Publish assignments, view student submissions and record marks
- Complaint desk with status filters and resolution remarks

**Timetable has been removed from this version as requested.** The legacy timetable table is dropped automatically when the application initializes the database.

## Requirements
- Windows 10/11 (or another OS with Python support)
- Python 3.10 or newer
- Internet connection for the first dependency installation

## Run on Windows

1. Extract the `CampusConnect` project folder.
2. Open the folder in VS Code.
3. Open Terminal → New Terminal.
4. Create a virtual environment:

   ```powershell
   py -m venv venv
   ```

5. Activate it:

   ```powershell
   .\venv\Scripts\Activate.ps1
   ```

   If PowerShell blocks activation, use Command Prompt and run:

   ```cmd
   venv\Scripts\activate.bat
   ```

6. Install the dependency:

   ```bash
   python -m pip install -r requirements.txt
   ```

7. Start the application:

   ```bash
   python app.py
   ```

8. Open this address in your browser:

   http://127.0.0.1:5000

Keep the terminal window open while using the website. Press `Ctrl + C` in the terminal to stop the server.

## Demo login credentials

| Role | Email | Password |
|---|---|---|
| Administrator | `admin@campusconnect.edu` | `Admin@123` |
| Student | `student@campusconnect.edu` | `Student@123` |

New students can also register from the public homepage. The demo credentials are for local demonstration only. Change them before any real deployment.

## Database

The SQLite database is stored at `instance/campusconnect.db`. The current project archive includes sample records for demonstration. Back up this file before making manual database changes.

If you intentionally want a fresh sample database, stop the application, make a backup, delete `instance/campusconnect.db`, and start the application again. The application will recreate the database and insert demo data.

A random session secret is generated automatically in `instance/.secret_key` on first run. Keep this file private and do not upload it publicly. You can instead configure the `SECRET_KEY` environment variable.

## Project structure

```text
Campus Connect/
├── app.py
├── database.py
├── schema.sql
├── requirements.txt
├── README.md
├── instance/
│   └── campusconnect.db
├── static/
│   ├── css/style.css
│   └── js/script.js
└── templates/
    ├── admin/
    ├── student/
    └── shared page templates
```

## Verification performed

The updated code passed Python syntax compilation and Flask test-client checks for:
- Public homepage and notices
- Student and admin authentication and role restrictions
- Student dashboard, profile, attendance, assignments, library and complaint pages
- Student complaint registration and tracking
- Admin complaint filters and status/remark updates
- Assignment creation, student submission and admin grading
- Notice creation
- Student deletion and related complaint cleanup
- CSRF rejection for POST requests without a valid token
- Removal of the timetable route, navigation links and database table

These are local automated tests, not a substitute for a final manual demonstration on the target laptop/browser.

## Notes

- Run with `python app.py` for local college demonstration only.
- The development server is bound to `127.0.0.1` and debug mode is disabled.
- For public hosting, configure HTTPS, a private `SECRET_KEY`, secure cookie settings and a production WSGI server.

## Public deployment on Render

This project can be deployed as a Render Python Web Service.

- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn app:app`
- Environment variable: `SECRET_KEY` (set a long random value in Render; do not commit it)

The included SQLite database provides demonstration data at initial deployment. Render Free web services use an ephemeral filesystem: records created or changed while the service runs can be lost when the service restarts, redeploys, or spins down. Use a persistent database such as PostgreSQL for durable public use. The free Render Postgres offering has its own time/usage limitations; check current Render pricing and limits before relying on it.
