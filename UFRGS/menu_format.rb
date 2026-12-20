# frozen_string_literal: true

# Kept inside UFRGS/ so its standalone container can use the same formatter.
module MenuFormat
  MAIN = ['principal', 'prato', 'carne', 'peixe', 'prato principal', 'prato principal padrao'].freeze
  ALTERNATIVES = ['opcao', '2ª opcao', 'opcao ao prato principal (ovo)'].freeze
  DIETS = {
    'opcao vegana' => 'opção vegana', 'vegano' => 'opção vegana', 'vegana' => 'opção vegana',
    'prato vegano' => 'opção vegana',
    'opcao vegetariana' => 'opção vegetariana', 'vegetariano' => 'opção vegetariana',
    'vegetariana' => 'opção vegetariana', 'prato vegetariano' => 'opção vegetariana'
  }.freeze
  ACRONYMS = /\b(?:bbq|cpf|msg|pts|pvt|ru|uht)\b/i

  def self.sentence_case(text)
    text.downcase.sub(/\p{L}/, &:upcase).gsub(ACRONYMS, &:upcase)
  end

  def self.dietary_option(dish, diet)
    value = sentence_case(dish)
    suffix = " (#{diet})"
    value.end_with?(suffix) ? value : value + suffix
  end

  def self.meal(items)
    mains, alternatives, other = [], [], []
    original_order = items.map do |raw|
      item = raw.gsub(/[[:space:]]+/, ' ').strip
      label, _, dish = item.partition(':')
      key = label.strip.downcase.unicode_normalize(:nfd).gsub(/\p{Mn}/, '')
      dish = dish.strip
      if !dish.empty? && MAIN.include?(key)
        value = sentence_case(dish)
        mains << value
      elsif !dish.empty? && DIETS.key?(key)
        value = dietary_option(dish, DIETS[key])
        alternatives << value
      else
        value = %w[observacao observacoes].include?(key) ? item : sentence_case(item)
        group = !dish.empty? && ALTERNATIVES.include?(key) ? alternatives : other
        group << value
      end
      value
    end
    mains.empty? ? original_order : mains + alternatives + other
  end
end
