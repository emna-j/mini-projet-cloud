from flask import Flask, request, jsonify
from flask_sqlalchemy import SQLAlchemy
import redis
import json
import os
from prometheus_flask_exporter import PrometheusMetrics

app = Flask(__name__)

# Prometheus metrics
metrics = PrometheusMetrics(app, group_by='endpoint')

# Configuration PostgreSQL
app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv(
    'DATABASE_URL',
    'postgresql://admin:admin@db:5432/tasks'
)
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

# Connexion Redis
redis_client = redis.Redis(
    host=os.getenv('REDIS_HOST', 'redis'),
    port=6379,
    db=0,
    decode_responses=True
)

# Modèle de données
class Task(db.Model):
    __tablename__ = 'task'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    done = db.Column(db.Boolean, default=False)

# Créer les tables au démarrage
with app.app_context():
    db.create_all()

@app.route('/tasks', methods=['GET'])
def get_tasks():
    """Récupérer les tâches avec cache Redis"""
    
    # Incrémenter le compteur de visites
    visit_count = redis_client.incr('visit_count')
    
    # Vérifier le cache
    cached_data = redis_client.get('tasks_cache')
    
    if cached_data:
        return jsonify({
            'source': 'cache',
            'visits': visit_count,
            'data': json.loads(cached_data)
        }), 200
    
    # Sinon, aller en base de données
    tasks = Task.query.all()
    tasks_data = [{'id': t.id, 'title': t.title, 'done': t.done} for t in tasks]
    
    # Mettre en cache pour 30 secondes
    redis_client.setex('tasks_cache', 30, json.dumps(tasks_data))
    
    return jsonify({
        'source': 'database',
        'visits': visit_count,
        'data': tasks_data
    }), 200

@app.route('/tasks', methods=['POST'])
def create_task():
    """Créer une nouvelle tâche"""
    data = request.json
    
    if not data or 'title' not in data:
        return jsonify({'error': 'Le champ title est requis'}), 400
    
    task = Task(title=data['title'])
    db.session.add(task)
    db.session.commit()
    
    # Invalider le cache après création
    redis_client.delete('tasks_cache')
    
    return jsonify({'id': task.id, 'title': task.title}), 201

@app.route('/tasks/<int:task_id>', methods=['DELETE'])
def delete_task(task_id):
    """Supprimer une tâche par son ID"""
    task = Task.query.get_or_404(task_id)
    db.session.delete(task)
    db.session.commit()
    
    # Invalider le cache après suppression
    redis_client.delete('tasks_cache')
    
    return jsonify({'message': 'Supprimé'}), 200

@app.route('/stats', methods=['GET'])
def get_stats():
    """Récupérer les statistiques Redis"""
    return jsonify({
        'visit_count': redis_client.get('visit_count') or 0
    }), 200

import socket

@app.route('/whoami')
def whoami():
    """Identifier quelle instance a répondu"""
    return jsonify({'hostname': socket.gethostname()}), 200

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5001)