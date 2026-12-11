# Comandos de Zanaves.

# Uso diario sin NER (solo regex).
run:
	GSK_RENDERER=cairo python3 app/zanaves.py

# Uso diario con NER (requiere ner-setup, hecho una vez).
ner:
	GSK_RENDERER=cairo .venv/bin/python app/zanaves.py

# Instalacion unica del NER: venv con PyGObject del sistema + modelo es_core_news_md.
ner-setup:
	uv venv --system-site-packages
	uv pip install "presidio-analyzer[spacy]"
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
