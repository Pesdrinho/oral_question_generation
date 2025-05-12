#!/usr/bin/env python
"""
Script para executar o gerador de questões jurídicas.
Execute este arquivo a partir da raiz do projeto.
"""

import argparse
from .main import kickoff
from .api import iniciar_api

def main():
    """Ponto de entrada principal para a aplicação."""
    parser = argparse.ArgumentParser(description="Gerador de Questões Jurídicas para Concursos")
    
    subparsers = parser.add_subparsers(dest="comando", help="Comando a ser executado")
    
    # Comando para modo interativo
    interativo_parser = subparsers.add_parser("interativo", help="Executar no modo interativo")
    
    # Comando para executar a API
    api_parser = subparsers.add_parser("api", help="Executar como API REST")
    
    args = parser.parse_args()
    
    if args.comando == "api":
        print("Iniciando API...")
        iniciar_api()
    else:
        # Modo interativo por padrão
        print("Iniciando modo interativo...")
        kickoff()

if __name__ == "__main__":
    main() 