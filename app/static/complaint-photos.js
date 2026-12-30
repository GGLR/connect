// Keep originals on the device. Reuse the same encoded bytes on a network retry.
function complaintPhotos(send) {
  const el = id => document.getElementById(id);
  const picker = el('pick'), add = el('add-photo'), list = el('photo-list');
  const total = el('photo-total'), error = el('photo-error');
  const items = [];
  const size = n => n < 1000000 ? Math.max(1, Math.round(n / 1000)) + ' KB' : (n / 1000000).toFixed(2) + ' MB';
  let busy = false, replacing = -1;
  function choose(index) {
    replacing = index;
    picker.multiple = index < 0;
    picker.value = '';
    picker.click();
  }
  function remove(i) {
    const [old] = items.splice(i, 1);
    if (old.url) URL.revokeObjectURL(old.url);
    render();
  }
  function render() {
    list.replaceChildren();
    let before = 0, after = 0;
    const failed = items.some(x => x.error);
    items.forEach((item, i) => {
      const card = el('photo-card').content.cloneNode(true);
      const img = card.querySelector('img'), info = card.querySelector('small');
      card.querySelector('b').textContent = item.name;
      if (item.blob) {
        img.src = item.url;
        img.alt = 'Pratonton gambar ' + (i+1);
        img.hidden = false;
        before += item.original;
        after += item.blob.size;
        info.textContent = size(item.original) + ' → ' + size(item.blob.size);
      } else {
        info.className = 'invalid';
        info.textContent = item.error;
      }
      const [change, discard] = card.querySelectorAll('button');
      change.disabled = discard.disabled = busy;
      change.onclick = () => choose(i);
      discard.onclick = () => remove(i);
      list.append(card);
    });
    add.hidden = items.length === 4;
    add.disabled = busy;
    send.disabled = busy || failed;
    el('photo-count').textContent = items.length + ' / 4';
    total.textContent = before ? 'Jumlah saiz: ' + size(before) + ' → ' + size(after) +
      (before > after ? ' · Jimat ' + Math.round(100*(1-after/before)) + '%' : '') :
      'Gambar dioptimumkan pada peranti anda sebelum dihantar.';
    error.hidden = !failed;
    error.querySelector('span').textContent = failed ? 'Tukar atau buang gambar yang gagal sebelum meneruskan.' : '';
  }
  async function optimise(file) {
    if (file.size > 25000000) throw Error('Saiz melebihi 25 MB.');
    if (!['image/jpeg','image/png','image/webp'].includes(file.type)) throw Error('Pilih JPEG, PNG atau WebP.');
    const input = new Image();
    const url = URL.createObjectURL(file);
    const canvas = document.createElement('canvas');
    try {
      input.src = url;
      await input.decode();
      const width = input.naturalWidth, height = input.naturalHeight;
      if (!width || !height) throw Error();
      // Encode from pixels to discard EXIF/GPS. Four slots stay below 3.6 MB.
      for (const edge of [1800, 1400, 1100, 800]) {
        const ratio = Math.min(1, edge / Math.max(width, height));
        canvas.width = Math.max(1, Math.round(width*ratio));
        canvas.height = Math.max(1, Math.round(height*ratio));
        const ctx = canvas.getContext('2d', {alpha:false});
        ctx.fillStyle = '#fff';
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.imageSmoothingQuality = 'high';
        ctx.drawImage(input, 0, 0, canvas.width, canvas.height);
        for (const quality of [0.88, 0.78, 0.68]) {
          const blob = await new Promise(done => canvas.toBlob(done, 'image/jpeg', quality));
          if (blob && blob.size > 0 && blob.size < 900000 && blob.type === 'image/jpeg') return blob;
        }
      }
      throw Error();
    } catch {
      throw Error('Gambar tidak dapat diproses pada peranti ini.');
    } finally {
      input.removeAttribute('src');
      URL.revokeObjectURL(url);
      canvas.width = canvas.height = 0;
    }
  }
  add.onclick = () => choose(-1);
  picker.onchange = async () => {
    const files = Array.from(picker.files);
    picker.value = '';
    if (busy || !files.length) return;
    if (files.length > (replacing < 0 ? 4-items.length : 1)) {
      total.textContent = 'Maksimum empat gambar. Pilihan baharu belum ditambah. Pilih sehingga ' + (4-items.length) + ' lagi.';
      return;
    }
    busy = true;
    render();
    try {
      for (const [i,file] of files.entries()) {
        total.textContent = 'Mengoptimumkan gambar ' + (i+1) + ' daripada ' + files.length + '…';
        const item = {name:file.name, original:file.size};
        try {
          item.blob = await optimise(file);
          item.url = URL.createObjectURL(item.blob);
        } catch (e) {
          item.error = e.message;
        }
        if (replacing < 0) items.push(item);
        else {
          if (items[replacing].url) URL.revokeObjectURL(items[replacing].url);
          items[replacing] = item;
        }
        render();
      }
    } finally {
      busy = false;
      render();
    }
  };
  return data => {
    if (busy || items.some(x=>!x.blob)) return false;
    items.forEach((item,i) => data.append('photo', item.blob, (send.form.id === 'volunteer' ? 'surat-krt-' : 'aduan-') + (i+1) + '.jpg'));
    return true;
  };
}
