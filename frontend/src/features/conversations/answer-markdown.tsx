import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

export function AnswerMarkdown({ text }: { text: string }) {
  return (
    <div className="answer-markdown">
      <Markdown
        skipHtml
        remarkPlugins={[remarkGfm]}
        disallowedElements={['img', 'iframe', 'object', 'embed', 'video', 'audio', 'source']}
        components={{ a: ({ children }) => <span>{children}</span> }}
      >
        {text}
      </Markdown>
    </div>
  );
}
