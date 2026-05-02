from flask import Flask, render_template

from bank import bank_bp, init_db as init_bank_db


def create_app():
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "dev-change-me"
    app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024

    # Register future tool blueprints here.
    # Example:
    # from gym.routes import gym_bp
    # app.register_blueprint(gym_bp, url_prefix="/gym")
    app.register_blueprint(bank_bp, url_prefix="/bank")

    @app.route("/")
    def index():
        return render_template("index.html")

    with app.app_context():
        init_bank_db()

    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=True, port=5001)
