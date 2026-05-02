from flask import Flask, render_template


def create_app():
    app = Flask(__name__)

    # Register future tool blueprints here.
    # Example:
    # from gym.routes import gym_bp
    # from bank.routes import bank_bp
    # app.register_blueprint(gym_bp, url_prefix="/gym")
    # app.register_blueprint(bank_bp, url_prefix="/bank")

    @app.route("/")
    def index():
        return render_template("index.html")

    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=True, port=5001)
