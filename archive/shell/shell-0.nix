{ pkgs ? import <nixpkgs> {} }:

let
  pythonEnv = pkgs.python312.withPackages (ps: with ps; [
    numpy
    pandas
    scipy
    matplotlib
    # fastquant n'est pas dans nixpkgs → installé via pip plus bas
  ]);
in
pkgs.mkShell {
  buildInputs = [
    pythonEnv
    pkgs.ta-lib

    # Librairies C requises pour compilation TA-Lib wrapper
    pkgs.stdenv.cc.cc.lib
    pkgs.zlib
  ];

  shellHook = ''
    echo "🔧 Initialisation de l'environnement Python..."

    # LD_LIBRARY_PATH avec toutes les libs nécessaires
    export LD_LIBRARY_PATH="${pkgs.stdenv.cc.cc.lib}/lib:${pkgs.zlib}/lib:${pkgs.ta-lib}/lib:$LD_LIBRARY_PATH"
    export TA_LIBRARY_PATH=${pkgs.ta-lib}/lib
    export TA_INCLUDE_PATH=${pkgs.ta-lib}/include

    # Créer un dossier local pour les packages pip
    mkdir -p .pip_packages
    export PYTHONPATH="$PWD/.pip_packages:$PYTHONPATH"

    # Installer les packages manquants via pip
    echo "📦 Installation des dépendances pip (yfinance, TA-Lib wrapper, fastquant)..."
    pip install --target .pip_packages --quiet yfinance TA-Lib fastquant || true

    echo ""
    echo "✅ Environnement MIF Pipeline prêt!"
    echo "📊 Python: $(python --version)"

    # Vérifications des packages
    python -c "import numpy; print('📦 numpy: OK')" || echo "❌ numpy manquant"
    python -c "import pandas; print('📦 pandas: OK')" || echo "❌ pandas manquant"
    python -c "import matplotlib; print('📦 matplotlib: OK')" || echo "❌ matplotlib manquant"
    python -c "import talib; print('📦 TA-Lib wrapper: OK')" || echo "⚠️  TA-Lib wrapper à installer"
    python -c "import yfinance; print('📦 yfinance: OK')" || echo "⚠️  yfinance à installer"
    python -c "import fastquant; print('📦 fastquant: OK')" || echo "⚠️  fastquant à installer"
    echo ""
  '';
}
