#!/bin/zsh -f
set -eu
cd "${0:A:h}"

if [[ ! -t 0 ]]; then
  print '请在访达中双击本文件，在本机终端里输入密钥。'
  exit 1
fi

# run.command reuses an existing service, which would miss the new credentials.
HUB_PORT=''
for port in {8767..8786}; do
  if ! /usr/sbin/lsof -nP -t -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    HUB_PORT=$port
    break
  fi
done
if [[ -z "$HUB_PORT" ]]; then
  print '没有可用端口，请先在之前的 GPT 启动窗口按 Control + C。'
  exit 1
fi
export HUB_PORT

print '会后行动台 · 模型服务'
print '密钥只供本次运行使用。录音在本机转写。'
print '使用云端分析或问答会将会议文字发给所选服务，可能产生费用。'
print '1  OpenAI 官方（默认）     2  其他兼容服务'
print '3  DeepSeek             4  MiniMax'
print '5  本机模型，仅 127.0.0.1'
read -r 'provider?选择接口（1–5）　'
export LLM_MODELS=''
case "$provider" in
  1|'')
    OPENAI_BASE_URL='https://api.openai.com/v1'
    LLM_MODEL='gpt-5.4-mini'
    ;;
  2)
    read -r 'OPENAI_BASE_URL?输入服务商提供的 HTTPS Base URL（一般以 /v1 结尾）　'
    if [[ "$OPENAI_BASE_URL" != https://?* || "$OPENAI_BASE_URL" == *[[:space:]@?#]* ]]; then
      print '请填写 HTTPS 接口地址，地址中不要包含密钥。'
      exit 1
    fi
    LLM_MODEL=''
    ;;
  3)
    OPENAI_BASE_URL='https://api.deepseek.com'
    LLM_MODEL='deepseek-flash'
    ;;
  4)
    OPENAI_BASE_URL='https://api.minimax.cn/v1'
    LLM_MODEL='MiniMax-M4'
    ;;
  5)
    read -r 'localPort?本机模型端口（默认 11434）　'
    localPort="${localPort:-11434}"
    if [[ ! "$localPort" =~ '^[1-9][0-9]{0,4}$' ]] || (( localPort > 65535 )); then
      print '端口应在 1 到 65535 之间。'
      exit 1
    fi
    OPENAI_BASE_URL="http://127.0.0.1:$localPort/v1"
    LLM_MODEL=''
    ;;
  *)
    print '请重新打开并选择 1 至 5。'
    exit 1
    ;;
esac
if [[ "$provider" != 1 && -n "$provider" ]]; then
  if [[ -n "$LLM_MODEL" ]]; then print "直接回车使用预设模型 $LLM_MODEL。请以服务商账户可用模型为准。"; fi
  read -r 'models?输入服务商支持的模型 ID，多个用英文逗号分隔，首项为默认模型　'
  if [[ -z "$models" ]]; then models="$LLM_MODEL"; fi
  if [[ ! "$models" =~ '^[a-zA-Z0-9][a-zA-Z0-9_./:-]{0,127}(,[a-zA-Z0-9][a-zA-Z0-9_./:-]{0,127})*$' || "$models" == *://* || "$models" == *sk-* ]]; then
    print '请填写有效的模型 ID，不要填密钥。'
    exit 1
  fi
  LLM_MODEL="${models%%,*}"
  LLM_MODELS="$models"
fi
if [[ "$provider" == 5 ]]; then
  OPENAI_API_KEY='local-only-placeholder'
else
  print '请只使用所选服务商签发的密钥。'
  read -rs 'OPENAI_API_KEY?在此粘贴 API Key（不显示字符），然后按回车　'
  print
  if [[ -z "$OPENAI_API_KEY" || "$OPENAI_API_KEY" == *[[:space:]]* ]]; then
    print '未输入密钥或密钥包含空白，已取消启动。'
    exit 1
  fi
fi
export OPENAI_BASE_URL LLM_MODEL OPENAI_API_KEY
print '请在新页面选择「新建会议 → 分析方式 → DeepAgents 模型 → 分析模型」。'
print '也可在已保存的会议详情中换模型。确认重新提取后会保存新版。'
print '保持本窗口开启。按 Control + C 可结束本次服务。'
exec ./run.command
