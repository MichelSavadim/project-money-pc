# Project Money para Windows

Aplicativo de finanças pessoais em Python 3.10 ou superior. Usa Tkinter para a interface e SQLite para guardar os dados localmente.

## Instalar no Windows

Baixe **ProjectMoney-Setup-x64.exe** na [release mais recente](https://github.com/MichelSavadim/project-money-pc/releases/latest) e execute o instalador. O pacote inclui Python e Tkinter e funciona no Windows 10 e 11 x64. A instalação é feita para o usuário atual e cria o atalho **Project Money** no menu Iniciar.

## Abrir a partir do código-fonte

Dê duplo clique em **Abrir Project Money.cmd** ou execute `python launcher.py` nesta pasta. Use uma instalação do Python com Tcl/Tk e com o comando `python` no PATH. Não há dependências para instalar pelo pip.

## Fluxos disponíveis

- Cadastre contas com saldo inicial e moeda. Os totais são exibidos por moeda em Contas e Transações. Use **Ocultar saldo** para exibir `***` nos saldos. A preferência é lembrada ao reabrir o aplicativo.
- Use as oito categorias iniciais do Android ou cadastre outras. Registre despesas, receitas e transferências. Para registrar uma transferência, preencha as duas contas e seus respectivos valores.
- Consulte o saldo atual, as receitas e as despesas por mês. Use o planejamento para acompanhar limites mensais de despesas por categoria e moeda.
- Importe e exporte transações no CSV Zenmoney de 13 colunas, em UTF-8, com ponto e vírgula. A importação cria contas e categorias necessárias e ignora registros CSV idênticos. Saldos iniciais e limites mensais ficam no banco local.

O banco é criado em `%LOCALAPPDATA%\Project Money\project-money.sqlite3`. Para fazer backup completo, feche o aplicativo e copie esse arquivo.

Esta primeira versão tem armazenamento local e troca de transações por CSV. PDFs, conexão bancária e sincronização automática com o Android ficam fora desta versão.

## Atualizações

O aplicativo consulta a release estável mais recente ao abrir e novamente a cada hora enquanto estiver aberto. **Procurar atualizações** consulta o GitHub na hora. **Pular esta versão** dispensa o aviso automático daquela release, que continua disponível pela busca manual.

Na edição instalada, ao aceitar, o app baixa o instalador da release, confere a soma SHA-256, fecha o processo atual e reabre ao concluir a instalação. Na edição Python, o app baixa o ZIP da tag e guarda a versão em `%LOCALAPPDATA%\Project Money\versions`. Na primeira abertura, **O que há de novo** mostra as notas da release. O banco de dados permanece no mesmo local. Use **Abrir Project Money.cmd** para abrir a versão mais recente instalada.

Para distribuir uma atualização, publique uma release estável no GitHub com uma tag maior no formato `vMAJOR.MINOR.PATCH`, apontando para o commit desejado. Atualize também o arquivo `VERSION` nesse commit para que a versão aberta diretamente da pasta do código seja identificada corretamente. O GitHub gera o ZIP da tag para a edição Python. Para a edição instalada, gere e anexe os dois arquivos do pacote a um rascunho antes de publicar a release.

## Licença

O código e os demais materiais originais do Project Money estão sob [CC0 1.0 Universal](LICENSE). Os ícones em `assets/categorias/` vieram do material Android usado como referência. Esses recursos de terceiros permanecem sujeitos aos direitos dos respectivos titulares.

## Gerar o instalador

Em um Windows x64 com Python, instale PyInstaller 6.22.0 em um ambiente virtual e tenha o compilador **ISCC.exe** do Inno Setup 6 disponível. Execute `./build-windows.ps1`. Use `-Python` e `-InnoCompiler` se as ferramentas estiverem em outros caminhos. O script gera **ProjectMoney-Setup-x64.exe** e **ProjectMoney-Setup-x64.exe.sha256** em `dist/windows`. Anexe os dois arquivos à release com os nomes gerados.
