"""Testes que cruzam a fronteira de mais de um app.

Não é um app do Django: é só um pacote de testes. Mora fora dos apps de
propósito — um teste de isolamento precisa de `contas` e `pacientes` ao mesmo
tempo, e colocá-lo dentro de `core` violaria a regra de dependência que ele
mesmo existe para proteger.

Teste de um app só continua dentro do app.
"""
