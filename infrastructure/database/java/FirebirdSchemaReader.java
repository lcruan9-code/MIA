import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.File;
import java.sql.*;
import java.util.*;

/**
 * Leitor de schema Firebird via Jaybird.
 *
 * Chamada:
 *   java -cp "jaybird.jar;jackson-*.jar" FirebirdSchemaReader <caminho.fdb> [usuario] [senha]
 *
 * Saida: JSON com tabelas, colunas e amostra.
 */
public class FirebirdSchemaReader {

    /**
     * Linhas lidas por tabela para a amostra.
     *
     * Era 5, fixo. Cinco linhas bastam para "ver como o dado parece", mas nao
     * para INFERIR o que a coluna guarda: numa tabela de 100 colunas, 69
     * ficavam indefinidas por falta de valor nao-nulo, e o perfilador semantico
     * da MIA ficava cego justamente onde mais precisa enxergar (sistema legado
     * com nome de coluna abreviado). 150 e' barato — sao SELECT FIRST, nao
     * table scan — e da base estatistica para o digito verificador de GTIN,
     * CNPJ e afins se sustentarem.
     */
    private static final int LINHAS_DE_AMOSTRA =
        Integer.getInteger("mia.amostra.linhas", 150);

    public static void main(String[] args) throws Exception {
        if (args.length < 1) {
            System.err.println("Uso: FirebirdSchemaReader <caminho.fdb> [usuario] [senha]");
            System.exit(1);
        }

        // Jaybird monta a URL embedded como texto: barra invertida do Windows
        // atrapalha o parse e o driver acaba caindo em erro de login em vez de
        // abrir o arquivo. O worker ja' fazia esta troca em GfilConexao; a
        // leitura da MIA nao fazia, e por isso o mesmo banco que o worker abre
        // dava "Error occurred during login" aqui.
        String caminho = args[0].replace(File.separatorChar, '/');
        String usuario = args.length > 1 ? args[1] : "sysdba";
        String senha = args.length > 2 ? args[2] : "masterkey";
        // Donos alternativos para tentar em EMBEDDED, separados por virgula.
        // Alguns bancos vem com a role SYSDBA travada pelo fornecedor: o login
        // como sysdba falha (ISC 335545106) mesmo com o arquivo intacto. O
        // engine embedded confia na identidade local e dispensa senha, entao
        // conectar como o DONO do banco abre normalmente. Quem sabe o nome do
        // dono e' o caderno da MIA, nao este arquivo — por isso vem por
        // argumento, e nao cravado aqui.
        String[] donos = (args.length > 3 && !args[3].isBlank())
            ? args[3].split(",")
            : new String[0];

        Connection conexao = null;
        List<String> urlsTentadas = new ArrayList<>();
        String[] urls = {
            "jdbc:firebirdsql:embedded:" + caminho,
            "jdbc:firebirdsql://localhost:3050/" + caminho,
            "jdbc:firebirdsql://127.0.0.1:3050/" + caminho
        };

        SQLException ultimoErro = null;
        for (String url : urls) {
            urlsTentadas.add(url);
            try {
                conexao = DriverManager.getConnection(url, usuario, senha);
                break;
            } catch (SQLException e) {
                ultimoErro = e;
            }
        }

        // Credencial padrao falhou: tenta os donos conhecidos em embedded.
        if (conexao == null) {
            String urlEmbedded = "jdbc:firebirdsql:embedded:" + caminho + "?charSet=Cp1252";
            for (String dono : donos) {
                String limpo = dono.trim();
                if (limpo.isEmpty()) continue;
                urlsTentadas.add(urlEmbedded + " (dono " + limpo + ")");
                try {
                    // Embedded ignora a senha; o que importa e' a identidade.
                    conexao = DriverManager.getConnection(urlEmbedded, limpo, "x");
                    break;
                } catch (SQLException e) {
                    ultimoErro = e;
                }
            }
        }

        ObjectMapper mapper = new ObjectMapper();
        ObjectNode resultado = mapper.createObjectNode();
        resultado.put("caminho", caminho);
        ArrayNode urlsNode = resultado.putArray("urls_tentadas");
        for (String u : urlsTentadas) urlsNode.add(u);

        if (conexao == null) {
            resultado.put("erro", "nao_foi_possivel_conectar");
            resultado.put("detalhe", ultimoErro != null ? ultimoErro.getMessage() : "unknown");
            System.out.println(mapper.writerWithDefaultPrettyPrinter().writeValueAsString(resultado));
            System.exit(0);
        }

        DatabaseMetaData meta = conexao.getMetaData();
        ArrayNode tabelas = resultado.putArray("tabelas");

        try (ResultSet rs = meta.getTables(null, null, "%", new String[]{"TABLE"})) {
            while (rs.next()) {
                String nome = rs.getString("TABLE_NAME");
                if (nome.startsWith("RDB$") || nome.startsWith("MON$") || nome.startsWith("SEC$")) {
                    continue;
                }
                ObjectNode tabela = tabelas.addObject();
                tabela.put("nome", nome);

                ArrayNode colunas = tabela.putArray("colunas");
                try (ResultSet rsCol = meta.getColumns(null, null, nome, "%")) {
                    while (rsCol.next()) {
                        ObjectNode coluna = colunas.addObject();
                        coluna.put("nome", rsCol.getString("COLUMN_NAME"));
                        coluna.put("tipo", rsCol.getString("TYPE_NAME"));
                        coluna.put("tamanho", rsCol.getInt("COLUMN_SIZE"));
                        coluna.put("nulo_ok", rsCol.getInt("NULLABLE") == DatabaseMetaData.columnNullable);
                    }
                }

                ArrayNode amostra = tabela.putArray("amostra");
                try (Statement stmt = conexao.createStatement();
                     ResultSet rsAmostra = stmt.executeQuery("SELECT FIRST " + LINHAS_DE_AMOSTRA + " * FROM \"" + nome + "\"")) {
                    ResultSetMetaData rsMeta = rsAmostra.getMetaData();
                    int colCount = rsMeta.getColumnCount();
                    while (rsAmostra.next()) {
                        ObjectNode linha = amostra.addObject();
                        for (int i = 1; i <= colCount; i++) {
                            String valor = rsAmostra.getString(i);
                            linha.put(rsMeta.getColumnName(i), valor);
                        }
                    }
                } catch (SQLException e) {
                    // ignora amostra se nao conseguir ler
                }
            }
        }

        resultado.put("conectado", true);
        System.out.println(mapper.writerWithDefaultPrettyPrinter().writeValueAsString(resultado));
        conexao.close();
    }
}
