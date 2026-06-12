from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

db = SQLAlchemy()


class Transaction(db.Model):
    __tablename__ = "transactions"

    id                  = db.Column(db.Integer, primary_key=True)
    checkout_request_id = db.Column(db.String(100), unique=True, nullable=False)
    merchant_request_id = db.Column(db.String(100))
    phone               = db.Column(db.String(20), nullable=False)
    amount              = db.Column(db.Integer, nullable=False)
    reference           = db.Column(db.String(100))
    description         = db.Column(db.String(200))
    status              = db.Column(db.String(20), default="pending")  # pending/success/failed
    result_code         = db.Column(db.Integer)
    result_desc         = db.Column(db.String(200))
    receipt_number      = db.Column(db.String(50))   # MpesaReceiptNumber on success
    created_at          = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at          = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            "id":                   self.id,
            "checkout_request_id":  self.checkout_request_id,
            "merchant_request_id":  self.merchant_request_id,
            "phone":                self.phone,
            "amount":               self.amount,
            "reference":            self.reference,
            "description":          self.description,
            "status":               self.status,
            "result_code":          self.result_code,
            "result_desc":          self.result_desc,
            "receipt_number":       self.receipt_number,
            "created_at":           self.created_at.isoformat() if self.created_at else None,
            "updated_at":           self.updated_at.isoformat() if self.updated_at else None,
        }