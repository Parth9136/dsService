import os

from flask import Flask, request, jsonify
from service.messageService import MessageService
from service.kafkaProducer import KafkaExpenseProducer
from service.plannerService import PlannerService

app = Flask(__name__)
app.config.from_pyfile('config.py')
app.config['JSON_SORT_KEYS'] = False

messageService = MessageService()
kafkaProducer = KafkaExpenseProducer()
plannerService = PlannerService()


@app.route('/v1/ds/message', methods=['POST'])
def handle_message():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data.get('message'):
        return jsonify({"error": "Request body must contain a 'message' string"}), 400

    message = data.get('message', '')
    user_id = data.get('user_id', 'default')
    result = messageService.process_message(message)
    if result is None:
        return jsonify({"error": "Not a bank/payment SMS or no transaction amount found"}), 400

    payload = dict(result)
    payload["user_id"] = user_id

    # Deduplication id from inbox scan or live SMS (optional)
    if data.get('external_id'):
        payload["external_id"] = str(data.get('external_id'))

    # Preserve original transaction date (epoch ms) for calendar & monthly totals
    ts = data.get('timestamp') or data.get('created_at_ms')
    if ts is not None:
        try:
            ts_ms = int(float(ts))
            if ts_ms < 10_000_000_000:  # seconds -> ms
                ts_ms *= 1000
            payload["created_at"] = ts_ms
        except (TypeError, ValueError):
            pass

    try:
        published = kafkaProducer.publish_expense(payload, user_id)
    except Exception as exc:
        app.logger.error("Failed to publish expense event to Kafka: %s", exc)
        return jsonify({"error": "Expense extracted but Kafka publish failed", "details": str(exc)}), 503

    return jsonify(published)


@app.route('/v1/ds/budget/parse', methods=['POST'])
def parse_budget_text():
    data = request.get_json(silent=True) or {}
    text = data.get('text', '')
    if not str(text).strip():
        return jsonify({"error": "Please provide a 'text' description of your income, fixed costs and goal."}), 400

    try:
        parsed = messageService.parse_budget_text(text, birthday=data.get('birthday'))
        return jsonify(parsed), 200
    except Exception as exc:
        app.logger.error("Budget text parsing failed: %s", exc)
        return jsonify({"error": "Could not parse budget details right now. Please fill the fields manually.", "details": str(exc)}), 500


@app.route('/v1/ds/budget/plan', methods=['POST'])
def budget_plan():
    data = request.get_json(silent=True) or {}
    profile = data.get('profile') or {}
    expenses = data.get('expenses') or []
    if not isinstance(profile, dict) or not isinstance(expenses, list):
        return jsonify({"error": "'profile' must be an object and 'expenses' must be a list"}), 400

    try:
        plan = plannerService.build_plan(profile, expenses)
        return jsonify(plan), 200
    except Exception as exc:
        app.logger.error("Budget plan generation failed: %s", exc)
        return jsonify({"error": "Could not generate financial plan right now.", "details": str(exc)}), 500


@app.route('/', methods=['GET'])
def handle_get():
    return 'Hello world', 200


@app.route('/health', methods=['GET'])
def health():
    return jsonify({"status": "ok"}), 200


if __name__ == "__main__":
    app.run(host=os.getenv("HOST", "0.0.0.0"), port=int(os.getenv("PORT", "8000")), debug=False, threaded=True)
