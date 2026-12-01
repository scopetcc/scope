# Publicar o Scope no Render

Este guia usa o Blueprint definido em `render.yaml`. O banco e o web service estão no plano Free; os recursos gratuitos têm limites e não são recomendados para produção.

## Conectar o GitHub e criar o Blueprint

1. Confirme que `render.yaml` e `build.sh` estão commitados na branch `gordojogadelado`.
2. Entre no [Render Dashboard](https://dashboard.render.com/) e conecte sua conta do GitHub, se ainda não estiver conectada.
3. Clique em **New +** e escolha **Blueprint**.
4. Selecione o repositório do Scope e a branch `gordojogadelado`.
5. Confira os recursos detectados: o banco `scope-db` e o web service `scope`, ambos no plano Free.
6. Quando o Render pedir `DJANGO_SUPERUSER_PASSWORD`, informe uma senha forte. Ela não deve ser colocada no repositório.
7. Revise as variáveis e confirme a criação. O Render gera `DJANGO_SECRET_KEY` e conecta `DATABASE_URL` ao banco.

## Variáveis de ambiente

O Blueprint configura estas variáveis:

| Variável | Valor ou origem |
| --- | --- |
| `DATABASE_URL` | String de conexão do banco `scope-db`, preenchida pelo Render |
| `DJANGO_SECRET_KEY` | Gerada pelo Render |
| `DJANGO_DEBUG` | `0` |
| `PYTHON_VERSION` | `3.13.5` |
| `DJANGO_SUPERUSER_USERNAME` | `admin` |
| `DJANGO_SUPERUSER_PASSWORD` | Preenchida por você no painel |
| `SEED_DEMO` | `0` por padrão |

O build instala as dependências, coleta os arquivos estáticos, aplica as migrações e cria o superusuário quando as duas variáveis de administrador estão preenchidas.

## Primeiro acesso

1. Aguarde o primeiro deploy terminar com sucesso.
2. Abra a URL pública mostrada na página do serviço `scope`.
3. Para entrar no admin, acrescente `/admin/` à URL e use `admin` e a senha definida no painel.

No plano Free, o web service pode desligar após 15 minutos sem acessos. O primeiro acesso depois disso pode levar cerca de um minuto para responder.

## Ver os logs

No Render Dashboard, abra o serviço `scope` e selecione **Logs**. Consulte os logs de build para instalação, arquivos estáticos, migrações e criação do administrador; use os logs do serviço para erros durante a execução. A área **Events** mostra o histórico de deploys.

## Banco Free e prazo de 30 dias

O Postgres Free expira 30 dias após a criação. Depois disso, fica inacessível, a menos que seja atualizado para um plano pago. Há um prazo adicional de 14 dias para fazer o upgrade; depois desse prazo, o Render exclui o banco e os dados. O plano Free não oferece backups.

Antes do vencimento, escolha uma destas opções:

- **Manter o banco:** faça o upgrade para um plano pago antes de expirar.
- **Migrar os dados:** exporte o banco enquanto ainda está acessível e restaure a cópia em outro Postgres. Guarde a cópia fora do repositório e proteja as credenciais.

Não espere o período de 14 dias para fazer a exportação: após a expiração, o banco pode ficar inacessível.

## Ligar ou desligar os dados de demonstração

No Render Dashboard, abra o serviço `scope`, vá a **Environment** e altere `SEED_DEMO`:

- Use `1` para executar `seed_demo` no próximo build/deploy.
- Use `0` para não executar o seed nos próximos builds.

Salve a alteração e inicie o deploy se ele não começar automaticamente. Desligar o seed não apaga os dados de demonstração que já foram gravados no banco.

## Referências

- [Blueprint YAML Reference](https://render.com/docs/blueprint-spec)
- [Setting Your Python Version](https://render.com/docs/python-version)
- [Deploy for Free](https://render.com/docs/free)
