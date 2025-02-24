TEST=test.jpl

all: run

compile: compiler.py
	python3 -m py_compile $^

run:
	python3 src/compiler.py $(TEST)

test2:
	@echo "Running tests for HW2..."
	make -C ./grader test-hw2 PART=all DIR=../src/

test3:
	@echo "Running tests for HW3..."
	make -C ./grader test-hw3 PART=all DIR=../src/

test4:
	@echo "Running tests for HW4..."
	make -C ./grader test-hw4 PART=all DIR=../src/

test5:
	@echo "Running tests for HW5..."
	make -C ./grader test-hw5 PART=all DIR=../scr/

clean:
	rm -fr __pycache__