# 🌱 ReUseHub – Campus Reuse & Exchange Platform

\<p align="center">   \<strong>A Smart Campus Marketplace for Reusing, Sharing and Exchanging Items\</strong> \</p>

\<p align="center">   🚀 \<a href="[https://reusehub-gvqi.onrender.com](https://reusehub-gvqi.onrender.com)">\<strong>Live Demo – Visit ReUseHub\</strong>\</a> \</p>

---

## 📌 About the Project

ReUseHub is a responsive campus marketplace developed using Flask and SQLite. It provides a platform for students to sell, donate, exchange, and reuse useful items such as books, calculators, lab coats, electronics, stationery, and other college essentials.

The main goal is to reduce campus waste, promote sustainability, and help students access affordable resources.

## ✨ Key Features

- 👨‍🎓 Student Registration and Login
- 📦 Create, Edit and Manage Item Listings
- 🔍 Search and Filter Items
- 💚 Wishlist and Recently Viewed Items
- 🔄 Buy, Sell, Donate and Exchange Options
- 📩 Item Request and Notification Management
- 📱 UPI Payment QR and Handoff QR
- 🛡️ Admin Dashboard
- 📊 Reuse Impact Dashboard
- 📈 Community Activity Statistics
- 🔐 Secure Password Hashing and CSRF Protection

## 🛠️ Technologies Used

| Technology  | Purpose               |
| ----------- | --------------------- |
| Python      | Backend Programming   |
| Flask       | Web Framework         |
| SQLite      | Database              |
| HTML5       | Web Structure         |
| CSS3        | Styling               |
| Bootstrap 5 | Responsive Design     |
| JavaScript  | Frontend Interactions |
| Jinja2      | Template Rendering    |

## 🖥️ Project Screenshots

\<!-- Add your project screenshots here -->

## ⚙️ Installation and Setup

### Requirements

- Python 3.10 or above
- Git
- Internet connection

### Step 1: Clone the Repository

```bash
git clone https://github.com/G-Charishma/ReUseHub.git
```

### Step 2: Open the Project Folder

```bash
cd ReUseHub
```

### Step 3: Create a Virtual Environment

```bash
py -3 -m venv .venv
```

### Step 4: Activate the Environment

```powershell
.\.venv\Scripts\Activate.ps1
```

### Step 5: Install Dependencies

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### Step 6: Run the Application

```bash
python app.py
```

Open your browser:

[http://127.0.0.1:5000](http://127.0.0.1:5000)

## 🗄️ Database

ReUseHub uses SQLite for storing:

- Student accounts
- Item listings
- Item requests
- Notifications
- Wishlist entries
- Reports
- Transactions
- Recently viewed items

The database and upload directories are initialized automatically when the application starts.

## 📱 QR Payment and Handoff

- Sellers can add their UPI ID through their profile.
- Buyers can view a UPI payment QR after a sale request is accepted.
- A separate handoff QR helps sellers confirm item delivery.
- Payments are completed externally through the buyer's UPI application.

## 🌍 Live Deployment

**Live Website:** [https://reusehub-gvqi.onrender.com](https://reusehub-gvqi.onrender.com)

**GitHub Repository:** [https://github.com/G-Charishma/ReUseHub](https://github.com/G-Charishma/ReUseHub)

## 🔒 Security

- Werkzeug password hashing
- Flask session management
- CSRF protection
- Parameterized SQL queries
- File upload restrictions
- Role-based access control

For production use, configure a unique secret key, secure administrator credentials, HTTPS, and persistent storage for the database and uploaded images.

## 🎯 Project Objective

To encourage sustainable consumption among students by creating a digital platform that makes sharing, exchanging, donating, and reusing campus resources simple and accessible.

---

\<p align="center">
&#x20; 🌱 \<strong>Reuse More. Waste Less. Build a Sustainable Campus!\</strong>
\</p>
