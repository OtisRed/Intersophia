const container = document.getElementById('privacy-administrators');

async function loadAdministrators() {
  try {
    const response = await fetch('/panel?widok=publiczni-wspoladministratorzy', { cache: 'no-store' });
    if (!response.ok) throw new Error('Nie udało się odczytać listy.');
    const { administrators } = await response.json();
    if (!Array.isArray(administrators) || !administrators.every(name => typeof name === 'string' && name.trim())) {
      throw new Error('Odpowiedź nie zawiera listy nazwisk.');
    }
    if (!administrators.length) {
      container.textContent = 'Lista współadministratorów jest obecnie pusta.';
      return;
    }
    const list = document.createElement('ul');
    for (const name of administrators) {
      const item = document.createElement('li');
      item.textContent = name;
      list.append(item);
    }
    container.replaceChildren(list);
  } catch {
    container.textContent = 'Lista jest chwilowo niedostępna. Możesz skorzystać z adresu kontaktowego poniżej.';
  }
}

if (container) void loadAdministrators();
