-- An image contributes its visible description to the Word memo.
-- GFM handles links, footnotes, fenced code and indented code in containers.
function Image(image)
  return pandoc.Span(image.caption)
end
