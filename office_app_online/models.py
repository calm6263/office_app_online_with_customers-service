from app import db
from datetime import datetime
from sqlalchemy import Index

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password = db.Column(db.String(100), nullable=False)

class Notification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    message = db.Column(db.Text, nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    is_read = db.Column(db.Boolean, default=False)
    link = db.Column(db.String(200))  # رابط مرتبط بالإشعار

    user = db.relationship('User', backref=db.backref('notifications', lazy='dynamic'))

class Transaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.String(20), nullable=False, index=True)  # تاريخ المعاملة (YYYY-MM-DD) مع فهرس
    time = db.Column(db.String(10), nullable=False)  # وقت المعاملة (HH:MM)
    user = db.Column(db.String(50), nullable=False, index=True)
    client_name = db.Column(db.String(100), nullable=False, index=True)  # مع فهرس
    phone = db.Column(db.String(20), index=True)  # مع فهرس
    office_location = db.Column(db.String(50))
    services = db.Column(db.Text, nullable=False)  # تخزين كـ JSON مع حالة كل خدمة
    university_name = db.Column(db.String(100))
    quantity = db.Column(db.Integer)
    total = db.Column(db.Float)
    payment_status = db.Column(db.String(20), index=True)  # مع فهرس
    payment_method = db.Column(db.String(20), index=True)
    receiver_number = db.Column(db.String(20))
    paid_amount = db.Column(db.Float, default=0.0)
    remaining_amount = db.Column(db.Float, default=0.0)
    paid_by = db.Column(db.String(50))
    receive_date = db.Column(db.String(20), index=True)
    delivery_date = db.Column(db.String(20), index=True)
    notes = db.Column(db.Text)
    source_language = db.Column(db.String(50), index=True)  # اللغة المصدر مع فهرس
    target_language = db.Column(db.String(50), index=True)  # اللغة الهدف مع فهرس
    status = db.Column(db.String(20), default='قيد التنفيذ', index=True)  # حالة المعاملة العامة مع فهرس
    paid_date = db.Column(db.String(20))  # تاريخ الدفع الفعلي (الجديد)
    is_pending = db.Column(db.Boolean, default=True, index=True)  # حالة الدفع مع فهرس
    is_edit = db.Column(db.Boolean, default=False)  # True إذا كانت معاملة معدلة

    # فهارس مركبة لأداء أفضل
    __table_args__ = (
        Index('idx_date_client', 'date', 'client_name'),
        Index('idx_date_payment', 'date', 'payment_status'),
        Index('idx_date_status', 'date', 'status'),
        Index('idx_payment_status_method', 'payment_status', 'payment_method'),
        Index('idx_client_phone', 'client_name', 'phone'),
    )

class TransactionFile(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    transaction_id = db.Column(db.Integer, db.ForeignKey('transaction.id'), index=True)
    file_path = db.Column(db.String(200))
    file_type = db.Column(db.String(20))  # image, pdf, word

# جدول جديد للمصاريف
class Expense(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.String(20), nullable=False, index=True)  # تاريخ الدفع
    amount = db.Column(db.Float, nullable=False)     # المبلغ
    description = db.Column(db.String(200))          # وصف المصروف (مكتب، نيوتاريوس)
    paid_by = db.Column(db.String(50))               # اسم المستخدم الذي أضاف المصروف