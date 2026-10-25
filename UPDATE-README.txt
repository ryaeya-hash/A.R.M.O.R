Update 4: challans (late fines, payment), complaints (online + TC note), notifications,
admin/TC review desk, and a separate violations database.
Unzip INTO your armor folder and choose "Replace the files".

1. (Recommended) create the separate violations database, once, in SQL Shell (psql):
     CREATE DATABASE armor_violations OWNER armor;
   then add these two lines to backend/.env  (see backend/.env.example):
     VIOLATIONS_DATABASE_URL=postgresql+psycopg2://armor:armor@localhost:5432/armor_violations
     INTERNAL_API_KEY=any-long-random-text
   (If you skip this, violations are stored in the main database and everything still works.)
2. Restart the backend:   cd ~/armor/backend ; source venv/Scripts/activate ; uvicorn app.main:app --reload
3. Create an admin and a TC (staff cannot register themselves):
     python create_staff.py create "Asha Menon" asha.admin@gmail.com 9876543211 admin
     python create_staff.py create "Vijay Rao" vijay.tc@gmail.com 9876543212 tc
4. Make a demo challan for a passenger (uses the sample CCTV clip):
     python demo_violation.py passenger@gmail.com
     python demo_violation.py passenger@gmail.com --days-old 25     (shows a late fee)
5. Passenger: http://localhost:5173/login -> Challans.     Admin / TC: http://localhost:5173/review/login
