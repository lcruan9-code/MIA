<#
  Vigia do OmniRoute.

  O OmniRoute nao morre por bug: ele morre quando a maquina SUSPENDE. O log da
  aplicacao para no meio de uma requisicao, sem erro e sem shutdown, e logo em
  seguida o Event Viewer registra o PowerEvent do Winlogon. Ao acordar, o
  processo nao volta -- e a recuperacao propria do `serve` (--max-restarts 2
  em 30s) nao cobre esse caso, porque nao houve crash para ela reagir.

  Este script e' idempotente: se o gateway responde, ele nao faz nada. So sobe
  quando o /health nao responde. Roda pelo Agendador de Tarefas no logon, a
  cada 3 minutos e no evento de retomada de energia.
#>

$ErrorActionPreference = 'SilentlyContinue'

$BaseUrl = if ($env:OMNIROUTE_BASE_URL) { $env:OMNIROUTE_BASE_URL } else { 'http://127.0.0.1:20128' }
$Cli     = Join-Path $env:APPDATA 'npm\omniroute.cmd'
$Log     = Join-Path $env:USERPROFILE '.omniroute\logs\vigia.log'

function Escrever([string]$texto) {
    $linha = "{0}  {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $texto
    Add-Content -Path $Log -Value $linha -Encoding utf8
}

function Respondendo {
    try {
        $r = Invoke-WebRequest -Uri "$BaseUrl/healthz" -TimeoutSec 8 -UseBasicParsing
        return $r.StatusCode -eq 200
    } catch { return $false }
}

if (Respondendo) { exit 0 }

# Uma segunda chance antes de reiniciar: logo apos acordar, a pilha de rede do
# Windows ainda esta subindo e o primeiro /health falha mesmo com o gateway vivo.
Start-Sleep -Seconds 10
if (Respondendo) { exit 0 }

if (-not (Test-Path $Cli)) { Escrever "CLI nao encontrado em $Cli"; exit 1 }

Escrever "gateway fora do ar -- subindo"
# O `stop` precisa rodar em processo com console PROPRIO. Chamado direto (& $Cli
# stop), ele dispara um evento CTRL_C que sobe pelo grupo de processos e derruba
# este script junto: pelo Agendador a tarefa terminava em 0xC000013A
# (STATUS_CONTROL_C_EXIT) antes mesmo de tentar subir o gateway. Rodando
# interativamente isso nao aparece -- so falha onde importa.
Start-Process -FilePath $Cli -ArgumentList 'stop' -WindowStyle Hidden -Wait
Start-Process -FilePath $Cli -ArgumentList 'serve','--daemon','--no-open' -WindowStyle Hidden

for ($i = 0; $i -lt 12; $i++) {
    Start-Sleep -Seconds 5
    if (Respondendo) { Escrever "no ar apos $((($i+1)*5)) s"; exit 0 }
}
Escrever "NAO subiu apos 60 s"
exit 1
