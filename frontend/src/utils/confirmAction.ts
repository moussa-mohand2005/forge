/** Keep approval controls in English regardless of the browser's UI language. */
export function confirmAction(message: string, action: string): Promise<boolean> {
  if (document.querySelector('dialog[open]')) return Promise.resolve(false);
  return new Promise(resolve => {
    const dialog = document.createElement('dialog');
    dialog.className = 'forge-confirm';
    dialog.lang = 'en';
    dialog.setAttribute('aria-labelledby', 'forge-confirm-message');
    const question = document.createElement('p');
    question.id = 'forge-confirm-message';
    question.textContent = message;
    const cancel = document.createElement('button');
    cancel.textContent = 'Cancel';
    cancel.autofocus = true;
    cancel.onclick = () => dialog.close();
    const approve = document.createElement('button');
    approve.textContent = action;
    approve.onclick = () => dialog.close('approved');
    dialog.append(question, cancel, approve);
    dialog.onclose = () => {
      dialog.remove();
      resolve(dialog.returnValue === 'approved');
    };
    document.body.append(dialog);
    try {
      dialog.showModal();
    } catch {
      dialog.remove();
      resolve(false);
    }
  });
}
