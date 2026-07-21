<template>
  <section class="panel voice-panel">
    <h2>🎤 语音交互</h2>

    <!-- 状态指示 -->
    <div class="voice-status" :class="statusClass">
      <span class="status-dot"></span>
      <span>{{ statusText }}</span>
    </div>

    <!-- 文本输入（模拟语音输入） -->
    <div class="voice-input">
      <input
        v-model="inputText"
        type="text"
        class="input-field"
        placeholder="输入指令或点击下方快速指令..."
        @keyup.enter="sendCommand"
        :disabled="processing"
      />
      <button class="send-btn" @click="sendCommand" :disabled="!inputText.trim() || processing">
        {{ processing ? '处理中...' : '发送' }}
      </button>
    </div>

    <!-- 快速指令 -->
    <div class="quick-commands">
      <button
        v-for="cmd in quickCommands"
        :key="cmd"
        class="quick-cmd"
        @click="inputText = cmd; sendCommand()"
        :disabled="processing"
      >
        {{ cmd }}
      </button>
    </div>

    <!-- 对话历史 -->
    <div class="chat-history" v-if="chatHistory.length > 0">
      <div class="history-title">对话历史</div>
      <TransitionGroup name="chat" tag="div" class="history-list">
        <div
          v-for="(item, i) in chatHistory"
          :key="i"
          class="chat-item"
          :class="item.role"
        >
          <div class="chat-avatar">{{ item.role === 'user' ? '👤' : '🚗' }}</div>
          <div class="chat-content">
            <div class="chat-text">{{ item.text }}</div>
            <div v-if="item.action" class="chat-action">
              <span class="action-tag">动作：{{ item.action }}</span>
              <span v-if="item.tts" class="tts-play" @click="playTTS(item.tts)">🔊</span>
            </div>
          </div>
        </div>
      </TransitionGroup>
    </div>

    <!-- 语音模块状态 -->
    <div class="voice-module-info">
      <div class="info-row">
        <span>Whisper 实时转写：</span>
        <span :class="moduleStatus.whisper ? 'ok' : 'warn'">
          {{ moduleStatus.whisper ? '✅ 已加载' : '⚠️ 未加载（降级到关键词）' }}
        </span>
      </div>
      <div class="info-row">
        <span>TTS 语音合成：</span>
        <span :class="moduleStatus.tts ? 'ok' : 'warn'">
          {{ moduleStatus.tts ? '✅ 边 TTS' : '⚠️ 边 TTS（edge-tts）' }}
        </span>
      </div>
    </div>
  </section>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'

const inputText = ref('')
const processing = ref(false)
const chatHistory = ref([])
const moduleStatus = ref({ whisper: false, tts: true })

const statusText = computed(() => {
  if (processing.value) return '正在处理您的指令...'
  if (chatHistory.value.length === 0) return '准备就绪，试试下方指令'
  return '在线（输入文本或点击快速指令）'
})

const statusClass = computed(() => ({
  'status-active': processing.value,
  'status-idle': !processing.value,
}))

const quickCommands = [
  '打开空调',
  '关闭空调',
  '播放音乐',
  '停止音乐',
  '导航到北京天安门',
  '胎压多少算正常',
  '降低音量',
  '车窗开一半',
]

async function sendCommand() {
  const text = inputText.value.trim()
  if (!text || processing.value) return
  processing.value = true

  // 1. 立即把用户输入加进历史
  chatHistory.value.push({ role: 'user', text })

  try {
    // 2. 调后端 /api/voice/process
    const r = await fetch('http://localhost:8000/api/voice/process', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text }),
    })
    const d = await r.json()

    // 3. 解析响应
    const reply = d.reply || d.response || '已收到'
    const action = d.action_code || d.action || ''
    const ttsText = d.tts_text || reply

    chatHistory.value.push({
      role: 'assistant',
      text: reply,
      action,
      tts: ttsText,
    })

    // 4. 限制历史长度
    if (chatHistory.value.length > 20) {
      chatHistory.value = chatHistory.value.slice(-20)
    }

    // 5. 播放 TTS
    playTTS(ttsText)
  } catch (e) {
    chatHistory.value.push({
      role: 'assistant',
      text: '语音服务暂不可用，请检查后端连接',
      action: 'error',
    })
  } finally {
    processing.value = false
    inputText.value = ''
  }
}

function playTTS(text) {
  if (!text) return
  try {
    const audio = new Audio(`http://localhost:8000/api/tts?text=${encodeURIComponent(text)}`)
    audio.volume = 0.8
    audio.play().catch(() => {})
  } catch (e) {}
}

async function checkModuleStatus() {
  try {
    const r = await fetch('http://localhost:8000/api/voice/state')
    if (r.ok) {
      const d = await r.json()
      moduleStatus.value = d.modules || moduleStatus.value
    }
  } catch (e) {}
}

onMounted(() => {
  checkModuleStatus()
  // 拉一次当前 location 写入问候语
  fetch('http://localhost:8000/api/location', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({}),
  }).catch(() => {})

  // 欢迎语
  setTimeout(() => {
    chatHistory.value.push({
      role: 'assistant',
      text: '你好！我是 EdgeGuard 语音助手，可以帮你控制车辆、查询知识、设置导航。',
      action: 'welcome',
      tts: '你好！我是 EdgeGuard 语音助手。',
    })
  }, 500)
})
</script>

<style scoped>
.voice-panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 16px;
}

.voice-status {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  padding: 6px 10px;
  border-radius: 6px;
}
.status-idle {
  background: rgba(34, 197, 94, 0.1);
  border: 1px solid rgba(34, 197, 94, 0.3);
  color: #4ade80;
}
.status-active {
  background: rgba(59, 130, 246, 0.15);
  border: 1px solid #3b82f6;
  color: #93c5fd;
  animation: pulse 1.5s infinite;
}
@keyframes pulse { 50% { opacity: 0.6; } }

.status-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: currentColor;
}

.voice-input {
  display: flex;
  gap: 6px;
}
.input-field {
  flex: 1;
  background: #1a2236;
  border: 1px solid #1e293b;
  color: #cbd5e1;
  padding: 6px 10px;
  border-radius: 6px;
  font-size: 13px;
  outline: none;
}
.input-field:focus { border-color: #22c55e; }
.input-field:disabled { opacity: 0.5; }

.send-btn {
  background: #22c55e;
  color: #000;
  border: none;
  padding: 6px 14px;
  border-radius: 6px;
  cursor: pointer;
  font-size: 12px;
  font-weight: bold;
}
.send-btn:hover { background: #4ade80; }
.send-btn:disabled { background: #334155; color: #94a3b8; cursor: not-allowed; }

.quick-commands {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
.quick-cmd {
  background: #1a2236;
  color: #cbd5e1;
  border: 1px solid #1e293b;
  padding: 4px 10px;
  border-radius: 12px;
  font-size: 11px;
  cursor: pointer;
}
.quick-cmd:hover {
  background: #22c55e;
  color: #000;
  border-color: #22c55e;
}
.quick-cmd:disabled { opacity: 0.4; cursor: not-allowed; }

.chat-history {
  margin-top: 6px;
  border-top: 1px solid #1e293b;
  padding-top: 8px;
  max-height: 240px;
  overflow-y: auto;
}
.history-title {
  font-size: 11px;
  color: #64748b;
  margin-bottom: 6px;
}
.history-list { display: flex; flex-direction: column; gap: 6px; }
.chat-item {
  display: flex;
  gap: 6px;
  font-size: 12px;
  align-items: flex-start;
}
.chat-avatar {
  flex-shrink: 0;
  font-size: 14px;
  width: 20px;
  text-align: center;
}
.chat-content {
  flex: 1;
  background: #0d1117;
  padding: 6px 8px;
  border-radius: 6px;
  border: 1px solid #1e293b;
}
.chat-item.user .chat-content {
  background: #1e3a5f;
  border-color: #1e40af;
  color: #93c5fd;
}
.chat-item.assistant .chat-content {
  background: #14532d;
  border-color: #166534;
  color: #86efac;
}
.chat-text { line-height: 1.4; }
.chat-action {
  margin-top: 4px;
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 10px;
  color: #94a3b8;
}
.action-tag {
  background: rgba(0, 0, 0, 0.3);
  padding: 1px 6px;
  border-radius: 3px;
}
.tts-play {
  cursor: pointer;
  font-size: 12px;
}
.tts-play:hover { color: #22c55e; }

.chat-enter-active { transition: all 0.3s ease-out; }
.chat-leave-active { transition: all 0.2s ease-in; }
.chat-enter-from { opacity: 0; transform: translateY(-8px); }
.chat-leave-to { opacity: 0; }

.voice-module-info {
  margin-top: 6px;
  border-top: 1px solid #1e293b;
  padding-top: 6px;
  font-size: 11px;
  color: #64748b;
}
.info-row {
  display: flex;
  justify-content: space-between;
  padding: 2px 0;
}
.info-row .ok { color: #4ade80; }
.info-row .warn { color: #fbbf24; }
</style>
