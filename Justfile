# Comandos de Zanaves.

# Uso diario: usa NER si .venv existe (ner-setup), si no solo regex.
run:
	GSK_RENDERER=cairo python3 app/zanaves.py

# Instalacion completa (launcher + escritorio + NER con el modelo de la config).
ner-setup:
	./install.sh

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
