
import os
import calendar
import io
from functools import wraps, lru_cache
from datetime import datetime, date
from flask import Flask, render_template, request, jsonify, send_file, session, redirect, url_for
from dotenv import load_dotenv
from supabase import create_client, Client

load_dotenv()

app = Flask(__name__)
app.secret_key = os.environ["FLASK_SECRET_KEY"]

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")

ESCOLA_ADMIN_EMAIL = os.environ["ESCOLA_ADMIN_EMAIL"].strip()
SUPABASE_AUTH_KEY = os.environ["SUPABASE_AUTH_KEY"]


def criar_auth_escola():
    return create_client(SUPABASE_URL, SUPABASE_AUTH_KEY).auth

if not SUPABASE_URL or not SUPABASE_KEY:
    raise RuntimeError("As variáveis SUPABASE_URL e SUPABASE_KEY devem estar configuradas no arquivo .env")

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)


# --- ROTAS DE AUTENTICAÇÃO & TROCA DE SENHA ---

@app.route("/")
def index():
    if session.get("escola_admin_id"):
        return redirect(url_for("escola_inicio"))

    return render_template("login.html")


@app.post("/escola/login")
def escola_login():
    dados = request.get_json(silent=True)
    if not isinstance(dados, dict):
        return jsonify(erro="Envie os dados do formulário."), 400

    usuario = dados.get("usuario")
    senha = dados.get("senha")

    if not isinstance(usuario, str) or not isinstance(senha, str):
        return jsonify(erro="Informe o usuário e a senha."), 400

    if usuario.strip().casefold() != "admin" or not senha:
        return jsonify(erro="Usuário ou senha inválidos."), 401

    auth = criar_auth_escola()
    try:
        resposta = auth.sign_in_with_password({
            "email": ESCOLA_ADMIN_EMAIL,
            "password": senha,
        })
    except Exception as erro:
        if getattr(erro, "code", None) == "invalid_credentials":
            return jsonify(erro="Usuário ou senha inválidos."), 401
        app.logger.warning("Falha no login da escola: %s", type(erro).__name__)
        return jsonify(erro="O login está indisponível. Tente novamente."), 503

    if resposta.user is None or resposta.session is None:
        return jsonify(erro="Não foi possível iniciar a sessão."), 401

    session.clear()
    session["escola_admin_id"] = str(resposta.user.id)
    return jsonify(destino=url_for("escola_inicio"))

@app.get("/escola")
def escola_inicio():
    if not session.get("escola_admin_id"):
        return redirect(url_for("index"))

    return render_template("escola_inicio.html")


@app.get("/escola/conta")
def escola_conta():
    if not session.get("escola_admin_id"):
        return redirect(url_for("index"))

    return render_template("escola_conta.html")


@app.post("/escola/conta/senha")
def escola_alterar_senha():
    admin_id = session.get("escola_admin_id")
    if not admin_id:
        return jsonify(erro="Entre novamente para alterar a senha."), 401

    dados = request.get_json(silent=True)
    if not isinstance(dados, dict):
        return jsonify(erro="Envie os dados do formulário."), 400

    atual = dados.get("senha_atual")
    nova = dados.get("nova_senha")
    confirmacao = dados.get("confirmacao")

    if not all(isinstance(valor, str) for valor in (atual, nova, confirmacao)):
        return jsonify(erro="Preencha todos os campos."), 400

    if not atual or len(nova) < 12:
        return jsonify(erro="Informe a senha atual e use ao menos 12 caracteres na nova."), 400

    if nova != confirmacao or nova == atual:
        return jsonify(erro="Confirme a nova senha e use uma senha diferente da atual."), 400

    auth = criar_auth_escola()
    try:
        resposta = auth.sign_in_with_password({
            "email": ESCOLA_ADMIN_EMAIL,
            "password": atual,
        })
    except Exception as erro:
        if getattr(erro, "code", None) == "invalid_credentials":
            return jsonify(erro="A senha atual está incorreta."), 401
        app.logger.warning("Falha na confirmação da senha: %s", type(erro).__name__)
        return jsonify(erro="Não foi possível confirmar a senha agora."), 503

    if resposta.user is None or str(resposta.user.id) != admin_id:
        session.clear()
        return jsonify(erro="Entre novamente para alterar a senha."), 401

    try:
        auth.update_user({"password": nova, "current_password": atual})
    except Exception as erro:
        if getattr(erro, "code", None) == "weak_password":
            return jsonify(erro="A nova senha não atende à política do Supabase."), 400
        app.logger.warning("Falha na troca de senha: %s", type(erro).__name__)
        return jsonify(erro="Não foi possível alterar a senha agora."), 503

    session.clear()
    return jsonify(destino=url_for("index"))


@app.post("/escola/sair")
def escola_sair():
    if not isinstance(request.get_json(silent=True), dict):
        return jsonify(erro="Solicitação inválida."), 400

    session.clear()
    return jsonify(destino=url_for("index"))

@app.route('/api/login', methods=['POST'])
def login():
    data = request.json or {}
    email = data.get('email', '').strip().lower()
    senha = data.get('senha', '').strip()

    if not email or not senha:
        return jsonify({"erro": "E-mail e senha são obrigatórios."}), 400

    try:
        res = supabase.table('usuarios').select('id, nome, email, nivel, modulos, senha_hash').eq('email', email).execute()
        if not res.data:
            return jsonify({"erro": "Credenciais inválidas."}), 401

        user = res.data[0]
        
        if user.get('senha_hash') and user['senha_hash'] != senha:
            try:
                valid_res = supabase.rpc('verificar_hash', {'senha': senha, 'hash': user['senha_hash']}).execute()
                if not valid_res.data:
                    return jsonify({"erro": "Credenciais inválidas."}), 401
            except Exception:
                return jsonify({"erro": "Credenciais inválidas."}), 401

        session['usuario_id'] = user['id']
        session['usuario_nome'] = user['nome']
        session['usuario_email'] = user['email']
        session['usuario_nivel'] = user['nivel']
        session['usuario_modulos'] = user.get('modulos') or []

        return jsonify({
            "mensagem": "Login realizado com sucesso!",
            "usuario": {
                "id": user['id'],
                "nome": user['nome'],
                "email": user['email'],
                "nivel": user['nivel'],
                "modulos": user.get('modulos') or []
            }
        })
    except Exception:
        return jsonify({"erro": "Erro de conexão com o banco de dados."}), 500

@app.route('/api/logout', methods=['POST'])
def logout():
    session.clear()
    return jsonify({"mensagem": "Sessão encerrada com sucesso."})

@app.route('/api/usuario_atual', methods=['GET'])
def usuario_atual():
    if 'usuario_id' not in session:
        return jsonify({"logado": False}), 401
    return jsonify({
        "logado": True,
        "usuario": {
            "id": session.get('usuario_id'),
            "nome": session.get('usuario_nome'),
            "email": session.get('usuario_email'),
            "nivel": session.get('usuario_nivel'),
            "modulos": session.get('usuario_modulos', [])
        }
    })

@app.route('/api/usuario/alterar_senha', methods=['POST'])
@login_required
def alterar_senha():
    data = request.json or {}
    senha_atual = data.get('senha_atual', '').strip()
    nova_senha = data.get('nova_senha', '').strip()

    if not senha_atual or not nova_senha:
        return jsonify({"erro": "Senha atual e nova senha são obrigatórias."}), 400

    u_id = session.get('usuario_id')
    res = supabase.table('usuarios').select('senha_hash').eq('id', u_id).execute()
    if not res.data:
        return jsonify({"erro": "Usuário não encontrado."}), 404

    user = res.data[0]
    if user.get('senha_hash') != senha_atual:
        return jsonify({"erro": "A senha atual informada está incorreta."}), 400

    supabase.table('usuarios').update({'senha_hash': nova_senha}).eq('id', u_id).execute()
    return jsonify({"mensagem": "Senha alterada com sucesso!"}), 200











