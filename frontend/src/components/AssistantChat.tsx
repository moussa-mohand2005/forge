import { useState } from 'react';
import { ArrowUpRight, Send, Sparkles, X } from 'lucide-react';

import { askForgeStream } from '../services/forgeApi';

type Message = { role: 'user' | 'assistant'; content: string };

type AssistantChatProps = {
  filePath: string;
  fileContent: string;
  initialPrompt?: string;
  onClose: () => void;
};

const suggestions = ['What should I fix first?', 'How can I improve test coverage?'];

export function AssistantChat({ filePath, fileContent, initialPrompt = '', onClose }: AssistantChatProps) {
  const [prompt, setPrompt] = useState(initialPrompt);
  const [messages, setMessages] = useState<Message[]>([]);
  const [error, setError] = useState('');
  const [isSending, setIsSending] = useState(false);
  const [streamingReply, setStreamingReply] = useState('');

  const send = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const question = prompt.trim();
    if (!question || isSending) return;

    setMessages((current) => [...current, { role: 'user', content: question }]);
    setError('');
    setIsSending(true);
    setStreamingReply('');

    try {
      const response = await askForgeStream({
        message: question,
        file_path: filePath || undefined,
        file_content: fileContent.slice(0, 250_000) || undefined,
      }, chunk => setStreamingReply(current => current + chunk));
      setMessages((current) => [...current, { role: 'assistant', content: response.answer }]);
      setStreamingReply('');
      setPrompt('');
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Forge could not answer this request.');
    } finally {
      setIsSending(false);
    }
  };

  return (
    <section className="chat-panel" aria-label="Forge assistant">
      <div className="chat-heading">
        <span><Sparkles size={18} /> Forge assistant</span>
        <button className="icon-button" aria-label="Close assistant" onClick={onClose}><X size={18} /></button>
      </div>
      <div className="chat-body">
        <span className="neutral-badge">LOCAL QWEN</span>
        <h3>Let’s make sense of your code.</h3>
        <p>{filePath ? `Using context from ${filePath}.` : 'Ask a question about your local project.'}</p>
        {messages.map((message, index) => (
          <div className={message.role === 'user' ? 'chat-message user-message' : 'chat-message'} key={`${message.role}-${index}`}>
            {message.content}
          </div>
        ))}
        {!messages.length && suggestions.map((question) => (
          <button className="chat-suggestion" onClick={() => setPrompt(question)} key={question} type="button">
            {question}<ArrowUpRight size={14} />
          </button>
        ))}
        {streamingReply && <div className="chat-message" dir="auto">{streamingReply}</div>}
        {isSending && <p className="chat-loading" role="status">{streamingReply ? 'Qwen is responding…' : 'Qwen is thinking…'}</p>}
        {error && <p className="chat-error" role="alert">{error}</p>}
      </div>
      <form onSubmit={send}>
        <input aria-label="Message" placeholder="Ask about your project…" value={prompt} onChange={(event) => setPrompt(event.target.value)} disabled={isSending} />
        <button aria-label="Send message" type="submit" disabled={isSending || !prompt.trim()}><Send size={17} /></button>
      </form>
    </section>
  );
}
