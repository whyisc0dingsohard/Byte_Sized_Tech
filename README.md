# Byte-Sized Tech

A consignment marketplace for pre-owned laptops, desktops and computer parts, built with Django.

Sellers bring in an item they no longer need. The store inspects it, grades it, lists it and sells it on their behalf, then pays the seller once the buyer's return window has closed. The seller keeps ownership until the sale, and the store earns a commission.

Built by **Jason Seah** and **Janson Chia** as the IS2108 (Full-stack Software Engineering for AI Solutions I) pair project at the National University of Singapore, October to November 2026.

## What it does

**For buyers**
- Browse nine categories, with live search, grade and price filters, and sorting
- Product pages showing condition grade, days on sale and discount
- Cart, checkout with simulated payment, and delivery or in-store pickup slots
- Order tracker (paid, packed, delivering, delivered), wishlist and reviews
- Returns within a set window, and warranty claims whose length depends on the item's grade
- "Recommended for you" and "Similar products" rows from a recommendation model

**For sellers**
- Describe an item and get a suggested price from a price model, then agree to the selling terms
- Follow the item through handover, inspection, listing, sale and payout on a timeline
- Listings expire after 45 days: relist at a lower price or retrieve the item in store
- Withdraw a listed item early, after confirming the penalty

**For staff**
- Separate staff login, with roles that each see only their own work (delivery, inspector, support, manager)
- Receive handed-over items, inspect them, set a revised price, and send failed items back to the seller
- Pack and deliver orders, handle returns and warranty claims, and see which sellers need a message
- Managers get a dashboard, a payouts page, business-rule settings, homepage banners and a page to retrain the models

## Who built what

We split the project by side of the business and merged our work through pull requests on GitHub.

| | Jason Seah | Janson Chia |
| --- | --- | --- |
| Focus | Customer side: buyers and sellers | Staff side: operations and management |
| Data | Consignment workflow design and most of the data models | Staff roles and access control |
| Features | Storefront, search, cart, checkout, orders, wishlist, reviews, seller sell flow, listing expiry and relisting, returns and warranty claims, account deletion | Staff login and role pages, receiving, inspection, order packing and delivery, returns queue, warranty review, seller reminders, payouts, manager dashboard, business rules, banners, customer records |
| Machine learning | Recommendation model (logistic regression), first price-model stub | Random Forest price model and in-app retraining |
| Other | Page layout and styling, demo data with real product photos, help page | Setup guide and demo logins |

## Machine learning

Both models are trained on synthetic data and saved in the repo, so the app runs without training anything.

- **Price model** (`ml/models/price_model.joblib`): a Random Forest that suggests a price when a seller describes an item.
- **Recommendation model** (`ml/models/rec_model.joblib`): a logistic regression trained on synthetic shoppers' browsing, used for the "Recommended for you" and "Similar products" rows.

Managers can retrain the recommendation model on logged browsing from the ML models page.

## Tech stack

Python 3.12, Django 5.2, SQLite, HTML, CSS and JavaScript, Chart.js, pandas, scikit-learn.

## Run it locally

From the `source` folder:

```bash
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt

cd bytesized
python manage.py migrate
python manage.py seed_core
python manage.py seed_demo
python manage.py runserver
```

Then open http://127.0.0.1:8000/. `seed_demo` creates demo customers (for example `aisha` / `demopass123`) and one account per staff role (`delivery1`, `inspector1`, `support1`, `manager1`); staff log in at `/staff/login/`. The full list of demo logins is in `source/readme.txt`.

To start again with fresh demo data:

```bash
python manage.py flush --noinput
python manage.py seed_core
python manage.py seed_demo
```

To regenerate the training data and retrain both models, from `bytesized`:

```bash
python ml/training/generate_price_data.py
python ml/training/train_price_model.py
python ml/training/generate_rec_data.py
python ml/training/train_rec_model.py
```

## Notes

- Payment is simulated; no real payment provider is connected.
- The manager dashboard loads Chart.js from a CDN, so its charts need an internet connection.
- Django's built-in admin is not used; all staff work happens in the app's own staff pages.
