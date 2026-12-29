// Run authorize() once as the sender. Deploy as a web app executing as the owner.
function authorize() {
  MailApp.getRemainingDailyQuota()
}
function doPost(e) {
  const props = PropertiesService.getScriptProperties()
  const reply = ok => ContentService.createTextOutput(JSON.stringify({ok})).setMimeType(ContentService.MimeType.JSON)
  const lock = LockService.getScriptLock()
  try {
    const msg = JSON.parse(e.postData.contents)
    const secret = props.getProperty('EMAIL_WEBHOOK_SECRET')
    const recipient = props.getProperty('ADMIN_EMAIL')
    if (!secret || secret.length < 32 || secret !== msg.key || !recipient ||
        msg.to !== recipient || !/^MERU[A-F0-9]{24}$/.test(msg.ref) ||
        !['Saliran','Lampu Jalan','Lubang Jalan','Banjir','Lain-lain'].includes(msg.category)) return reply(false)
    if (!lock.tryLock(3000)) return reply(false)
    const cache = CacheService.getScriptCache()
    if (cache.get(msg.ref)) return reply(true)
    MailApp.sendEmail({
      to: recipient, name: 'MERU CONNECT',
      subject: '[Aduan baharu] ' + msg.category + ' · ' + msg.ref,
      body: 'Aduan baharu telah diterima.\n\nRujukan: ' + msg.ref + '\nKategori: ' +
        msg.category + '\n\nLog masuk untuk tindakan lanjut.\nhttps://connect-flame-zeta.vercel.app/admin/login'
    })
    cache.put(msg.ref, 'sent', 21600)
    return reply(true)
  } catch (_) { return reply(false) }
  finally { if (lock.hasLock()) lock.releaseLock() }
}
