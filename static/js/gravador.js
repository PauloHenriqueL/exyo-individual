// Gravador do relato da sessão: grava no navegador, manda para transcrição e
// soma o texto ao que já está na caixa (nunca substitui o que foi digitado).
// `transcrevendo` é do formulário em volta: enquanto um áudio está na OpenAI,
// salvar mandaria o relato sem o texto que vem vindo.
function gravador(url) {
  return {
    gravando: false, ocupado: false, estado: '', _rec: null, _pedacos: [],
    async alternar() {
      if (this.gravando) { this._rec && this._rec.stop(); return; }
      if (!navigator.mediaDevices || !window.MediaRecorder) {
        this.estado = 'Gravação não suportada neste navegador.'; return;
      }
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        this._pedacos = [];
        this._rec = new MediaRecorder(stream);
        this._rec.ondataavailable = e => { if (e.data.size) this._pedacos.push(e.data); };
        this._rec.onstop = () => { stream.getTracks().forEach(t => t.stop()); this._enviar(); };
        this._rec.start();
        this.gravando = true;
        this.estado = 'Gravando…';
      } catch (e) {
        this.estado = 'Microfone indisponível ou sem permissão.';
      }
    },
    async _enviar() {
      this.gravando = false;
      this.ocupado = true;
      this.transcrevendo++;
      this.estado = 'Pode levar até 2 minutos.';
      const dados = new FormData();
      dados.append('audio', new Blob(this._pedacos, { type: 'audio/webm' }), 'audio.webm');
      const token = document.querySelector('[name=csrfmiddlewaretoken]').value;
      try {
        const r = await fetch(url, { method: 'POST', headers: { 'X-CSRFToken': token }, body: dados });
        const j = await r.json();
        if (!r.ok) { this.estado = j.erro || 'Falha na transcrição.'; return; }
        const campo = this.$refs.campo;
        campo.value = campo.value.trim() ? campo.value.trimEnd() + '\n' + j.texto : j.texto;
        campo.dispatchEvent(new Event('input', { bubbles: true }));
        this.estado = j.demonstrativo ? 'Transcrição simulada (sem OPENAI_API_KEY).' : 'Transcrito.';
      } catch (e) {
        this.estado = 'Falha ao enviar o áudio.';
      } finally {
        this.ocupado = false;
        this.transcrevendo--;
      }
    },
  };
}
