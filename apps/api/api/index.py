import os
import sys

# Add the parent directory (apps/api) to sys.path so 'main' can be imported
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from main import app
