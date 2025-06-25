from app import db, app
from models import Transaction
from datetime import datetime

with app.app_context():
    try:
        # إضافة عمود paid_date إذا لم يكن موجودًا
        db.engine.execute('ALTER TABLE transaction ADD COLUMN paid_date VARCHAR(20)')
        print("تمت إضافة العمود paid_date بنجاح")
        
        # تحديث المعاملات المدفوعة الحالية: نضع تاريخ المعاملة كتاريخ دفع افتراضي
        transactions = Transaction.query.filter_by(payment_status='مدفوعة').all()
        for trans in transactions:
            trans.paid_date = trans.date  # تاريخ الإنشاء
        db.session.commit()
        print(f"تم تحديث {len(transactions)} معاملة مدفوعة")
        
    except Exception as e:
        print(f"حدث خطأ أثناء الترحيل: {str(e)}")
        db.session.rollback()