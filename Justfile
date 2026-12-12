# Comandos de Zanaves.

# Uso diario: usa NER si .venv existe, si no solo regex.
run:
	GSK_RENDERER=cairo python3 app/zanaves.py

# Suite de tests.
test:
	python3 -m unittest discover -s tests

# Banco de prueba de deteccion (con .venv mide tambien el NER).
bench:
	@if [ -x .venv/bin/python ]; then .venv/bin/python bench/bench.py; else python3 bench/bench.py; fi

# Fuzz: historias aleatorias para cazar falsos positivos y faltantes.
fuzz:
	@if [ -x .venv/bin/python ]; then .venv/bin/python bench/fuzz.py; else python3 bench/fuzz.py; fi

# Instalacion completa (launcher + escritorio + icono + NER si hay uv).
install:
	./install.sh

# Quita launcher, escritorio e icono.
uninstall:
	./install.sh --uninstall
