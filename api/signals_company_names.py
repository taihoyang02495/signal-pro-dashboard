"""
signals_company_names.py — GET /api/signals/company-names
Returns merged US + KR company name dicts.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask, jsonify
from lib.batch_signal import US_COMPANY_NAMES, KR_COMPANY_NAMES

app = Flask(__name__)


@app.route("/api/signals/company-names")
def handler():
    try:
        names = dict(KR_COMPANY_NAMES)
        names.update(US_COMPANY_NAMES)
        return jsonify(names)
    except Exception as e:
        return jsonify({"error": str(e)}), 500
