# KARMIQ — Where Skills Find Work

KARMIQ is a college minor project built with Django. It is a professional networking and service marketplace platform connecting skilled workers (electricians, plumbers, carpenters, painters, AC technicians, and interior designers) with customers.

## Current MVP Features
- Responsive light-theme homepage with service category cards and "How KARMIQ Works"
- Separate Django apps for `accounts`, `workers`, and `services`
- Email + password Registration and Login with Django password hashing and CSRF protection
- Role-based accounts (`Worker` and `Customer`) using `UserProfile`
- Protected Worker Dashboard and Customer Dashboard with role-based access control (`403` on wrong role)
- POST-only CSRF-protected Logout

## Tech Stack
- Python & Django
- HTML, CSS, JavaScript, Bootstrap 5
- SQLite

## Run Locally

```powershell
# 1. Install dependencies
pip install -r requirements.txt

# 2. Apply database migrations
python manage.py migrate

# 3. Start the local server
python manage.py runserver
```

Open `http://127.0.0.1:8000/` in your browser.

## Run Tests

```powershell
python manage.py test
```
