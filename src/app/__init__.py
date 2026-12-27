import os

from flask import Flask, request, jsonify
from service.messageService import MessageService
from service.kafkaProducer import KafkaExpenseProducer

app = Flask(__name__)
app.config.from_pyfile('config.py')

messageService = MessageService()
kafkaProducer = KafkaExpenseProducer()


@app.route('/v1/ds/message', methods=['POST'])
def handle_message():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data.get('message'):
        return jsonify({"error": "Request body must contain a 'message' string"}), 400

    message = data.get('message', '')
    user_id = data.get('user_id', 'default')
    result = messageService.process_message(message)
    if result is None:
        return jsonify({"error": "Not a bank SMS or no expense found"}), 400

    try:
        published = kafkaProducer.publish_expense(result, user_id)
    except Exception as exc:
        app.logger.error("Failed to publish expense event to Kafka: %s", exc)
        return jsonify({"error": "Expense extracted but Kafka publish failed", "details": str(exc)}), 503

    return jsonify(published)


@app.route('/', methods=['GET'])
def handle_get():
    return 'Hello world', 200


@app.route('/health', methods=['GET'])
def health():
    return jsonify({"status": "ok"}), 200


if __name__ == "__main__":
    app.run(host=os.getenv("HOST", "0.0.0.0"), port=int(os.getenv("PORT", "8000")), debug=True)
