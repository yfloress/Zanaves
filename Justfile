# Comandos de Zanaves.

# Uso diario: usa NER si .venv existe (ner-setup), si no solo regex.
run:
	GSK_RENDERER=cairo python3 app/zanaves.py

# Instalacion unica del NER: venv con python gestionado por uv (wheels
# garantizados, sin compilar) + modelo es_core_news_md (~500 MB).
ner-setup:
	uv python install 3.12
	uv venv --python 3.12 --clear
	uv pip install spacy
	uv pip install "https://github.com/explosion/spacy-models/releases/download/es_core_news_md-3.8.0/es_core_news_md-3.8.0-py3-none-any.whl"

# Suite de tests.
test:
	python3 -m unittest discover -s tests

# Instalacion completa (launcher + escritorio + NER si hay uv).
install:
	./install.sh

# Instalacion sin descargar el modelo de nombres.
install-basic:
	./install.sh --no-ner

# Quita launcher y entrada de escritorio.
uninstall:
	./install.sh --uninstall
