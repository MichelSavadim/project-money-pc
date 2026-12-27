# Project Money para Windows

Aplicativo de finanças pessoais em Python 3.10 ou superior. Usa Tkinter para a interface e SQLite para guardar os dados localmente.

## Abrir

Dê duplo clique em **Abrir Project Money.cmd** ou execute `python app.py` nesta pasta. Use uma instalação do Python com Tcl/Tk e com o comando `python` no PATH. Não há dependências para instalar pelo pip.

## Fluxos disponíveis

- Cadastre contas com saldo inicial e moeda. Os totais são exibidos por moeda em Contas e Transações. Use **Ocultar saldo** para exibir `***` nos saldos. A preferência é lembrada ao reabrir o aplicativo.
- Use as oito categorias iniciais do Android ou cadastre outras. Registre despesas, receitas e transferências. Para registrar uma transferência, preencha as duas contas e seus respectivos valores.
- Consulte o saldo atual, as receitas e as despesas por mês. Use o planejamento para acompanhar limites mensais de despesas por categoria e moeda.
- Importe e exporte transações no CSV Zenmoney de 13 colunas, em UTF-8, com ponto e vírgula. A importação cria contas e categorias necessárias e ignora registros CSV idênticos. Saldos iniciais e limites mensais ficam no banco local.

O banco é criado em `%LOCALAPPDATA%\Project Money\project-money.sqlite3`. Para fazer backup completo, feche o aplicativo e copie esse arquivo.

Esta primeira versão tem armazenamento local e troca de transações por CSV. PDFs, conexão bancária e sincronização automática com o Android ficam fora desta versão.
