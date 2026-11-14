IS2108 Pair Project - Byte-Sized Tech
=====================================

Group number: PP37

Group members
-------------
1. Janson Chia            [GROUP LEADER? yes / no]
   Student number: [A0XXXXXXX]
   Email:          [exxxxxxx@u.nus.edu]
   Contact number: [XXXX XXXX]

2. Jason Seah Chee Yang   [GROUP LEADER? yes / no]
   Student number: [A0XXXXXXX]
   Email:          [exxxxxxx@u.nus.edu]
   Contact number: [XXXX XXXX]

Demo video (YouTube)
--------------------
[PASTE YOUTUBE LINK HERE]


How to run the web application
------------------------------
Needs Python 3.12. Run these from this "source" folder unless stated.

1. Create and activate a virtual environment, then install the packages:
       python3 -m venv venv
       source venv/bin/activate            (Windows: venv\Scripts\activate)
       pip install -r requirements.txt

2. Go into the Django project and set up the database with demo data:
       cd bytesized
       python manage.py migrate
       python manage.py seed_core          (the 9 categories and the 4 homepage banners)
       python manage.py seed_demo          (demo customers, staff, products, orders, returns and claims)

3. Start the server and open http://127.0.0.1:8000/
       python manage.py runserver

To start again with fresh demo data:
       python manage.py flush --noinput
       python manage.py seed_core
       python manage.py seed_demo


Logins (created by seed_demo)
-----------------------------
Customers (log in at /login/):
    jason / qwertyuiop1!        janson / qwertyuiop1!
    aisha / demopass123         wei_ming / demopass123        priya / demopass123

Staff (log in at /staff/login/, or the "Staff login" link in the footer).
Each role only sees its own pages:
    delivery1  / qwertyuiop1!   handovers, retrieval in store, delivering orders, collecting returns
    inspector1 / qwertyuiop1!   inspections, packing orders, editing listed products
    support1   / qwertyuiop1!   refunds, warranty claims, sellers to message, customer records
    manager1   / qwertyuiop1!   every staff page, plus the dashboard, payouts, business rules,
                                homepage banners and the machine learning models page


Machine learning models
-----------------------
Both trained models are saved in the project, so nothing needs to be trained to run the app:
    bytesized/ml/models/price_model.joblib   suggests a price when a seller describes an item
    bytesized/ml/models/rec_model.joblib     picks the "Recommended for you" and "Similar products" rows

The training data is synthetic. To regenerate it and retrain, from the bytesized folder:
    python ml/training/generate_price_data.py
    python ml/training/train_price_model.py
    python ml/training/generate_rec_data.py
    python ml/training/train_rec_model.py

The manager can also retrain the recommendation model on logged browsing from the
"ML models" staff page (Retrain now).


Notes
-----
- The manager dashboard draws its charts with Chart.js from a CDN, so it needs an internet
  connection. The figures still show without one.
- The default Django admin is not used. All staff work is done in the app's own staff pages.
- Homepage banner images must be 2000 x 700 px (or the same shape).
