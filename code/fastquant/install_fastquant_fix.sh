# install_fastquant_fix.sh
#!/bin/bash
echo "🔧 Installation de fastquant avec corrections..."

# Désinstaller pandas actuel
pip uninstall -y pandas

# Installer version compatible
pip install "pandas==1.5.3" "fastquant==0.1.3.18"

# Vérifier l'installation
python -c "import pandas; print(f'pandas: {pandas.__version__}')"
python -c "try: import fastquant; print('✅ fastquant OK')\nexcept Exception as e: print(f'❌ fastquant error: {e}')"
