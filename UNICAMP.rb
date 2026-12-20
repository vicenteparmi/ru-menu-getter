#!/usr/bin/env ruby
# frozen_string_literal: true

require 'cgi'
require 'date'
require 'json'
require 'net/http'
require 'openssl'
require 'optparse'
require 'time'
require 'timeout'
require 'uri'
require 'nokogiri'
require_relative 'collection_pauses'
require_relative 'UFRGS/menu_format'

module UnicampMenus
  NO_MEALS = 'Sem refeições disponíveis'
  WEEKDAYS = %w[Domingo Segunda-Feira Terça-Feira Quarta-Feira Quinta-Feira Sexta-Feira Sábado].freeze

  CAMPINAS_CARDAPIO_URL = 'https://www.prefeitura.unicamp.br/cardapio/'
  CAMPINAS_MENU_URL = 'https://sistemas.prefeitura.unicamp.br/apps/cardapio/index.php'
  REGIONAL_PAGE_URL = 'https://prefeituralimeira.unicamp.br/restaurantes-universitarios/'
  REGIONAL_MENU_URL = 'https://sistemas.prefeituralimeira.unicamp.br/RU/view/site/cardapio.php'

  RESTAURANTS = {
    'cam' => {
      'name' => 'Campinas, São Paulo',
      'university' => 'UNICAMP',
      'rus' => {
        'ru' => ['RU', 'Av. Érico Veríssimo, 50 - Cidade Universitária, Campinas - SP'],
        'ra' => ['Administração', 'Rua Bernardo Sayão, 198 - Cidade Universitária, Campinas - SP'],
        'rs' => ['Saturnino', 'Rua Saturnino de Brito, 314 - Cidade Universitária, Campinas - SP']
      }
    },
    'lim' => {
      'name' => 'Limeira, São Paulo',
      'university' => 'UNICAMP',
      'rus' => {
        'rli' => ['Campus I', 'Rua Paschoal Marmo, 1888 - Jardim Nova Itália, Limeira - SP, 13484-332'],
        'rlii' => ['Campus II', 'Rua Pedro Zaccaria, 1300 - Jardim São Paulo, Limeira - SP, 13484-350']
      }
    },
    'pir' => {
      'name' => 'Piracicaba, São Paulo',
      'university' => 'UNICAMP',
      'rus' => {
        'rfop' => ['FOP', 'Av. Limeira, 901 - Areião, Piracicaba - SP, 13414-903']
      }
    }
  }.freeze

  class Error < StandardError; end
  class NotPublished < Error; end

  TRANSIENT_NETWORK_ERRORS = [IOError, SystemCallError, Timeout::Error, OpenSSL::SSL::SSLError, EOFError].freeze

  class HttpClient
    USER_AGENT = 'CampusDine menu scraper/1.0 (+https://vicx.dev.br/campusdine/)'

    def get(url, params: {}, encoding: nil)
      uri = URI(url)
      uri.query = URI.encode_www_form(params) unless params.empty?
      request(uri, Net::HTTP::Get.new(uri), encoding: encoding)
    end

    def post(url, form:, encoding: nil)
      uri = URI(url)
      req = Net::HTTP::Post.new(uri)
      req.set_form_data(form)
      request(uri, req, encoding: encoding)
    end

    private

    def request(uri, req, encoding:)
      req['User-Agent'] = USER_AGENT
      req['Accept'] = 'text/html,application/json'
      response = with_retries do
        Net::HTTP.start(uri.host, uri.port, use_ssl: uri.scheme == 'https',
                       open_timeout: 15, read_timeout: 30) { |http| http.request(req) }
      end
      raise Error, "HTTP #{response.code} em #{uri}" unless response.is_a?(Net::HTTPSuccess)

      body = response.body
      return body unless encoding

      body.force_encoding(encoding).encode('UTF-8', invalid: :replace, undef: :replace)
    end

    def with_retries
      attempts = 0
      begin
        attempts += 1
        yield
      rescue *TRANSIENT_NETWORK_ERRORS => e
        raise if attempts >= 3

        warn "[HTTP] Falha transitória (#{e.class}); tentativa #{attempts + 1}/3"
        sleep(attempts)
        retry
      end
    end
  end

  module TextHelpers
    module_function

    def clean(value)
      CGI.unescapeHTML(value.to_s).gsub(/\u00a0/, ' ').gsub(/\s+/, ' ').strip
    end

    def lines(node)
      copy = node.dup
      copy.css('br').each { |br| br.replace("\n") }
      CGI.unescapeHTML(copy.text).split(/\r?\n/).map { |line| clean(line) }.reject(&:empty?)
    end

    def normalized(value)
      clean(value).downcase.unicode_normalize(:nfd).gsub(/\p{Mn}/, '').gsub(/[^a-z0-9]+/, ' ').strip
    end

    def weekday(date)
      WEEKDAYS[date.wday]
    end
  end

  class MealBuilder
    class << self
      def combine(standard, vegan)
        raise Error, 'Cardápio padrão ausente' if standard.nil? || standard.empty?
        raise Error, 'Cardápio vegano ausente' if vegan.nil? || vegan.empty?

        standard_norms = standard.map { |item| TextHelpers.normalized(strip_label(item)) }
        standard_main, *standard_sides = MenuFormat.meal(standard)
        vegan_main, *vegan_sides = vegan_items(vegan, shared: standard_norms)
        [standard_main, vegan_main, *standard_sides, *vegan_sides].uniq
      end

      def vegan_items(items, shared: [])
        items.each_with_index.filter_map do |item, index|
          value = strip_label(item)
          next if index.positive? && shared.include?(TextHelpers.normalized(value))

          MenuFormat.dietary_option(value, 'opção vegana')
        end
      end

      private

      def strip_label(item)
        item.sub(/\A(?:Prato principal|Opção vegana|Acompanhamentos?|Guarnição|Salada|Sobremesa|Refresco):\s*/i, '')
      end
    end
  end

  class CampinasParser
    RESTAURANT_CODES = %w[RU RA RS].freeze

    def parse_breakfast(html)
      doc = Nokogiri::HTML(html)
      text = doc.xpath('//li').map { |node| TextHelpers.clean(node.text) }
                .find { |line| line.match?(/Cardápio café da manhã:/i) }
      raise Error, 'Café da manhã de Campinas não encontrado' unless text

      value = text.sub(/.*Cardápio café da manhã:\s*/i, '').sub(/[.]\z/, '')
      items = value.split(/,|\s+e\s+/i).map { |item| MenuFormat.sentence_case(TextHelpers.clean(item)) }.reject(&:empty?)
      raise Error, 'Café da manhã de Campinas vazio' if items.empty?

      items
    end

    def discover_dates(html)
      doc = Nokogiri::HTML(html)
      dates = doc.css('a[href*="?d="]').filter_map do |link|
        query = URI.decode_www_form(URI(link['href']).query.to_s).to_h
        Date.iso8601(query['d']) if query['d']
      rescue Date::Error, URI::InvalidURIError
        nil
      end.uniq.sort
      raise Error, 'Nenhuma data publicada para Campinas' if dates.empty?

      dates
    end

    def parse_day(html, expected_date:, breakfast:)
      raise NotPublished, "Cardápio de Campinas ausente em #{expected_date}" if html.match?(/Não existe cardápio cadastrado/i)

      doc = Nokogiri::HTML(html)
      title = TextHelpers.clean(doc.at_css('.navbar-brand')&.text)
      raise Error, "Data de Campinas ausente em #{expected_date}" if title.empty?
      unless title.include?(expected_date.strftime('%d/%m'))
        raise Error, "Data inesperada em Campinas: #{title.inspect}, esperado #{expected_date.strftime('%d/%m')}"
      end

      cards = {}
      doc.css('.menu-section').each do |section|
        section_title = TextHelpers.clean(section.at_css('.menu-section-title')&.text)
        next unless section_title.match?(/\A(?:Almoço|Jantar)(?: Vegano)?\z/i)

        item_name = TextHelpers.clean(section.at_css('.menu-item-name')&.text)
        description = section.at_css('.menu-item-description')
        # The official page explicitly distinguishes an unpublished option from
        # a malformed card. Keep the notice separate from parser failures.
        notice = TextHelpers.clean(section.text)
        if notice.match?(/Não há (?:almoço|jantar)(?: vegano)? cadastrado!/i)
          cards[section_title.downcase] = :not_published
          next
        end
        next if item_name.empty? && description.nil?

        cards[section_title.downcase] = parse_card(section, expected_date: expected_date, meal: section_title.split.first)
      end

      meals = {
        lunch: build_meal(cards, 'almoço'),
        dinner: build_meal(cards, 'jantar')
      }
      if meals.values.compact.empty?
        raise NotPublished, "Refeições ainda não publicadas para #{expected_date}" if !cards.empty? && cards.values.all? { |card| card == :not_published }
        raise Error, "Nenhuma refeição encontrada em Campinas para #{expected_date}"
      end

      build_restaurant_days(expected_date, meals, breakfast)
    end

    private

    def parse_card(section, expected_date:, meal:)
      name = TextHelpers.clean(section.at_css('.menu-item-name')&.text)
      description = section.at_css('.menu-item-description')
      raise Error, 'Prato principal ou descrição ausente em Campinas' if name.empty? || description.nil?

      all_text = TextHelpers.clean(description.text)
      service_sentence = all_text[/As refeições serão servidas[^.]*\./i]
      restaurants = service_sentence && RESTAURANT_CODES.select { |code| service_sentence.match?(/\b#{code}\b/i) }.sort
      if service_sentence && restaurants.empty?
        raise Error, "Indicação de restaurantes ambígua: #{service_sentence}"
      end

      restaurants ||= special_service_restaurants(all_text, expected_date, meal)
      menu_lines = TextHelpers.lines(description).take_while { |line| !line.match?(/\AObservações?:/i) }
      { items: ["Prato principal: #{name}", *menu_lines], restaurants: restaurants }
    end

    # The temporary schedule is printed in the card itself on recess days.
    # Require a matching date range, restaurant and service for this exact meal.
    def special_service_restaurants(text, date, meal)
      schedule = text[/FUNCIONAMENTO DOS RESTAURANTES:\s*(.*)/i, 1]
      return unless schedule

      match = schedule.match(/\A(\d{2}\/\d{2})\s+a\s+(\d{2}\/\d{2}):\s*Somente\s+(RU|RA|RS)\.(.*)\z/i)
      return unless match && match[4].match?(/\b#{Regexp.escape(meal)}:\s*\d{1,2}h\d*/i)

      first_day, first_month = match[1].split('/').map(&:to_i)
      last_day, last_month = match[2].split('/').map(&:to_i)
      (date.year - 1..date.year).each do |year|
        first = Date.new(year, first_month, first_day)
        last_year = ([last_month, last_day] <=> [first_month, first_day]).negative? ? year + 1 : year
        last = Date.new(last_year, last_month, last_day)
        return [match[3].upcase] if (first..last).cover?(date)
      end
      nil
    end

    def build_meal(cards, name)
      standard = cards[name]
      vegan = cards["#{name} vegano"]
      return nil if standard == :not_published && vegan == :not_published
      if standard == :not_published || vegan == :not_published
        published = standard == :not_published ? vegan : standard
        raise Error, "Cardápio incompleto sem aviso de publicação para #{name}" unless published.is_a?(Hash)
        raise Error, "Indicação de restaurantes ausente para #{name}" unless published[:restaurants]

        items = if standard == :not_published
                  [*MealBuilder.vegan_items(published[:items]), 'Cardápio padrão ainda não publicado']
                else
                  [*MenuFormat.meal(published[:items]), 'Cardápio vegano ainda não publicado']
                end
        return { items: items, restaurants: published[:restaurants] }
      end
      return nil if standard.nil? && vegan.nil?
      raise Error, "Par padrão/vegano incompleto para #{name}" if standard.nil? || vegan.nil?
      # Some source cards omit the service sentence. Use only the explicit
      # indication in the paired card for the same meal and date, never lunch
      # to infer dinner or a fixed list of restaurants.
      restaurants = standard[:restaurants] || vegan[:restaurants]
      raise Error, "Indicação de restaurantes ausente para #{name}" unless restaurants
      if standard[:restaurants] && vegan[:restaurants] && standard[:restaurants] != vegan[:restaurants]
        raise Error, "Restaurantes divergentes entre os cardápios de #{name}"
      end

      { items: MealBuilder.combine(standard[:items], vegan[:items]), restaurants: restaurants }
    end

    def build_restaurant_days(date, meals, breakfast)
      { 'ru' => 'RU', 'ra' => 'RA', 'rs' => 'RS' }.each_with_object({}) do |(key, code), result|
        lunch = meals[:lunch]&.dig(:restaurants)&.include?(code) ? meals[:lunch][:items] : [NO_MEALS]
        dinner = meals[:dinner]&.dig(:restaurants)&.include?(code) ? meals[:dinner][:items] : [NO_MEALS]
        active = lunch != [NO_MEALS] || dinner != [NO_MEALS]
        next unless active

        serves_breakfast = key == 'rs' || (key == 'ru' && (1..5).cover?(date.wday))
        result[key] = payload(date, [serves_breakfast ? breakfast : [NO_MEALS], lunch, dinner])
      end
    end

    def payload(date, menu)
      { 'weekday' => TextHelpers.weekday(date), 'menu' => menu, 'timestamp' => 0 }
    end
  end

  class RegionalParser
    def discover_dates(html)
      doc = Nokogiri::HTML(html)
      dates = doc.css('input[name="data"]').filter_map do |input|
        Date.iso8601(input['value'])
      rescue Date::Error
        nil
      end.uniq.sort
      raise Error, 'Nenhuma data publicada para Limeira/Piracicaba' if dates.empty?

      dates
    end

    def parse_day(html, expected_date:)
      doc = Nokogiri::HTML(html)
      heading = doc.css('div').find { |node| TextHelpers.clean(node.text).start_with?(expected_date.strftime('%d/%m/%Y')) }
      raise Error, "Data regional ausente ou inesperada em #{expected_date}" unless heading

      lunch = parse_meal(doc.at_css('#normal'), 'almoço')
      dinner = parse_meal(doc.at_css('#vegetariano'), 'jantar')
      breakfast = parse_breakfast(doc)
      raise Error, "Nenhuma refeição regional encontrada para #{expected_date}" if [breakfast, lunch, dinner].compact.empty?

      distribute(expected_date, breakfast, lunch, dinner)
    end

    private

    def parse_meal(container, name)
      return nil unless container

      tables = container.css('table')
      return nil if tables.empty?
      raise Error, "Quantidade inesperada de tabelas para #{name}: #{tables.length}" unless tables.length == 2

      standard = parse_table(tables[0])
      vegan = parse_table(tables[1])
      MealBuilder.combine(standard, vegan)
    end

    def parse_table(table)
      items = table.css('td').filter_map do |cell|
        lines = TextHelpers.lines(cell)
        next if lines.empty? || lines.first.match?(/\ANota Técnica:/i)

        label = TextHelpers.clean(cell.at_css('strong')&.text).sub(/:\z/, '')
        values = lines.reject { |line| TextHelpers.normalized(line) == TextHelpers.normalized(label) }
        values = values.take_while { |line| !line.match?(/\ANota Técnica:/i) }
        next if values.empty? && label.empty?

        if values.empty?
          TextHelpers.clean(label.split.map(&:capitalize).join(' '))
        elsif label.empty?
          values.join(' ')
        else
          "#{label.split.map(&:capitalize).join(' ')}: #{values.join(' ')}"
        end
      end
      raise Error, 'Tabela regional sem itens' if items.empty?

      items
    end

    def parse_breakfast(doc)
      heading = doc.xpath("//*[contains(translate(normalize-space(text()), 'abcdefghijklmnopqrstuvwxyzáãâàéêíóõôúç', 'ABCDEFGHIJKLMNOPQRSTUVWXYZÁÃÂÀÉÊÍÓÕÔÚÇ'), 'CAFÉ DA MANHÃ')]").last
      return nil unless heading

      table = heading.xpath('following::table[1]').first
      return nil unless table

      items = table.css('td').map { |cell| TextHelpers.clean(cell.text).sub(/[.]\z/, '') }.reject(&:empty?)
      MenuFormat.meal(items.reject { |item| item.match?(/sujeito a alterações/i) })
    end

    def distribute(date, breakfast, lunch, dinner)
      schedule = if (1..5).cover?(date.wday)
                   { 'rli' => [true, true, true], 'rlii' => [true, true, true], 'rfop' => [true, true, true] }
                 elsif date.saturday?
                   { 'rlii' => [true, true, true], 'rfop' => [false, true, true] }
                 else
                   { 'rlii' => [true, true, false], 'rfop' => [false, true, false] }
                 end

      schedule.each_with_object({}) do |(restaurant, slots), result|
        menu = [breakfast, lunch, dinner].each_with_index.map do |meal, index|
          slots[index] && meal && !meal.empty? ? meal : [NO_MEALS]
        end
        next if menu.all? { |meal| meal == [NO_MEALS] }

        result[restaurant] = { 'weekday' => TextHelpers.weekday(date), 'menu' => menu, 'timestamp' => 0 }
      end
    end
  end

  class FirebaseStore
    def initialize(base_url:, auth:, http: HttpClient.new)
      raise Error, 'BASE_URL não configurada' if base_url.to_s.empty?
      raise Error, 'FIREBASE_KEY não configurada' if auth.to_s.empty?

      @base_url = base_url.sub(%r{/+$}, '')
      @auth = auth
      @http = http
    end

    def setup_restaurants
      RESTAURANTS.each do |city_key, city|
        patch("menus/#{city_key}", { 'name' => city['name'], 'university' => city['university'] })
        city['rus'].each do |restaurant_key, (name, address)|
          patch("menus/#{city_key}/rus/#{restaurant_key}", {
                  'name' => name,
                  'address' => address,
                  'displayMessage' => false,
                  'isNew' => city_key == 'cam',
                  'status' => city_key == 'cam' ? 'beta' : 'online',
                  'updateFrequency' => 'daily',
                  'updateModeIsAuto' => true
                })
        end
      end
    end

    def update_restaurant_names
      RESTAURANTS.each do |city_key, city|
        city['rus'].each do |restaurant_key, (name, _address)|
          path = "menus/#{city_key}/rus/#{restaurant_key}"
          next if get("#{path}/name") == name

          patch(path, { 'name' => name })
          raise Error, "Falha ao verificar nome em #{path}" unless get("#{path}/name") == name

          puts "[FIREBASE] #{city_key}/#{restaurant_key}: #{name} verificado"
        end
      end
    end

    def collection_pauses(city, restaurant)
      CollectionPauses.load(city, restaurant) { |path| get(path) }
    end

    def upload(all_menus)
      timestamp = Time.now.to_i
      all_menus.each do |city, restaurants|
        restaurants.each do |restaurant, dates|
          dates.each do |date, payload|
            data = payload.merge('timestamp' => timestamp)
            path = "archive/menus/#{city}/rus/#{restaurant}/menus/#{date}"
            put(path, data)
            stored = get(path)
            raise Error, "Falha ao verificar #{path}" unless stored == data

            puts "[FIREBASE] #{city}/#{restaurant}/#{date} gravado e verificado"
          end
        end
      end
    end

    private

    def firebase_uri(path)
      uri = URI("#{@base_url}/#{path}.json")
      uri.query = URI.encode_www_form(auth: @auth)
      uri
    end

    def request(path, klass, body: nil)
      uri = firebase_uri(path)
      req = klass.new(uri)
      req['Content-Type'] = 'application/json'
      req['User-Agent'] = HttpClient::USER_AGENT
      req.body = JSON.generate(body) if body
      attempts = 0
      begin
        attempts += 1
        response = Net::HTTP.start(uri.host, uri.port, use_ssl: uri.scheme == 'https',
                                   open_timeout: 15, read_timeout: 30) { |http| http.request(req) }
      rescue *TRANSIENT_NETWORK_ERRORS => e
        raise if attempts >= 3

        warn "[FIREBASE] Falha transitória em #{path} (#{e.class}); tentativa #{attempts + 1}/3"
        sleep(attempts)
        retry
      end
      raise Error, "Firebase HTTP #{response.code} em #{path}: #{response.body.to_s[0, 200]}" unless response.is_a?(Net::HTTPSuccess)

      JSON.parse(response.body)
    end

    def patch(path, body) = request(path, Net::HTTP::Patch, body: body)
    def put(path, body) = request(path, Net::HTTP::Put, body: body)
    def get(path) = request(path, Net::HTTP::Get)
  end

  class Runner
    attr_reader :errors

    def initialize(http: HttpClient.new, pauses: {}, today: CollectionPauses.today)
      @http = http
      @errors = []
      @pauses = pauses
      @today = today
    end

    def collect(campus: 'all')
      @errors.clear
      result = Hash.new { |cities, city| cities[city] = Hash.new { |restaurants, ru| restaurants[ru] = {} } }
      safely('Campinas') { collect_campinas(result) } if %w[all campinas].include?(campus) && collecting?(%w[cam], @today)
      safely('Limeira/Piracicaba') { collect_regional(result) } if %w[all regional].include?(campus) && collecting?(%w[lim pir], @today)
      raise Error, "Nenhum cardápio válido coletado. #{@errors.join('; ')}" if result.empty? && !@errors.empty?

      result
    end

    private

    def paused?(city, restaurant, date)
      CollectionPauses.active?(@pauses.fetch([city, restaurant], []), date)
    end

    def collecting?(cities, date)
      cities.any? { |city| RESTAURANTS.fetch(city).fetch('rus').keys.any? { |ru| !paused?(city, ru, date) } }
    end

    def safely(context)
      yield
    rescue NotPublished => e
      puts "[UNICAMP] #{context}: #{e.message}"
    rescue Error, Date::Error, URI::InvalidURIError, JSON::ParserError, *TRANSIENT_NETWORK_ERRORS => e
      message = "#{context}: #{e.class}: #{e.message}"
      @errors << message
      warn "[UNICAMP PARTIAL FAILURE] #{message}"
    end

    def collect_campinas(result)
      parser = CampinasParser.new
      breakfast = parser.parse_breakfast(@http.get(CAMPINAS_CARDAPIO_URL))
      index = @http.get(CAMPINAS_MENU_URL, encoding: 'ISO-8859-1')
      parser.discover_dates(index).each do |date|
        next unless collecting?(%w[cam], date)
        safely("Campinas/#{date}") do
          html = @http.get(CAMPINAS_MENU_URL, params: { d: date.iso8601 }, encoding: 'ISO-8859-1')
          parser.parse_day(html, expected_date: date, breakfast: breakfast).each do |restaurant, payload|
            next if paused?('cam', restaurant, date)
            result['cam'][restaurant][date.iso8601] = payload
          end
        end
      end
    end

    def collect_regional(result)
      parser = RegionalParser.new
      index = @http.get(REGIONAL_MENU_URL)
      parser.discover_dates(index).each do |date|
        next unless collecting?(%w[lim pir], date)
        safely("Limeira/Piracicaba/#{date}") do
          html = @http.post(REGIONAL_MENU_URL, form: { data: date.iso8601 })
          parser.parse_day(html, expected_date: date).each do |restaurant, payload|
            city = restaurant == 'rfop' ? 'pir' : 'lim'
            next if paused?(city, restaurant, date)
            result[city][restaurant][date.iso8601] = payload
          end
        end
      end
    end
  end

  module Env
    module_function

    def load(path = File.join(__dir__, '.env'))
      return unless File.file?(path)

      File.foreach(path) do |line|
        next if line.strip.empty? || line.lstrip.start_with?('#') || !line.include?('=')

        key, value = line.split('=', 2)
        value = value.strip.sub(/\A(["'])(.*)\1\z/, '\\2')
        ENV[key.strip] ||= value
      end
    end
  end

  module CLI
    module_function

    def run(argv)
      options = { dry_run: false, setup: false, campus: 'all' }
      OptionParser.new do |parser|
        parser.banner = 'Uso: ruby UNICAMP.rb [--dry-run] [--setup] [--campus all|campinas|regional] [--output FILE]'
        parser.on('--dry-run', 'Coleta e valida sem escrever no Firebase') { options[:dry_run] = true }
        parser.on('--setup', 'Cria/atualiza metadados-base antes do upload') { options[:setup] = true }
        parser.on('--campus CAMPUS', %w[all campinas regional], 'all, campinas ou regional') { |value| options[:campus] = value }
        parser.on('--output FILE', 'Salva os cardápios coletados em JSON') { |value| options[:output] = value }
      end.parse!(argv)

      Env.load
      store = nil
      pauses = {}
      unless options[:dry_run]
        store = FirebaseStore.new(base_url: ENV['BASE_URL'], auth: ENV['FIREBASE_KEY'])
        cities = { 'all' => %w[cam lim pir], 'campinas' => %w[cam], 'regional' => %w[lim pir] }
        cities.fetch(options[:campus]).each do |city|
          RESTAURANTS.fetch(city).fetch('rus').each_key do |restaurant|
            pauses[[city, restaurant]] = store.collection_pauses(city, restaurant)
          end
        end
      end
      runner = Runner.new(pauses: pauses)
      menus = runner.collect(campus: options[:campus])
      File.write(options[:output], JSON.pretty_generate(menus)) if options[:output]
      summary = menus.transform_values do |restaurants|
        restaurants.transform_values { |dates| dates.keys.sort }
      end
      puts JSON.pretty_generate(summary)
      return runner.errors.empty? ? 0 : 1 if options[:dry_run]

      store.setup_restaurants if options[:setup]
      store.update_restaurant_names
      store.upload(menus)
      puts '[UNICAMP] Cardápios válidos gravados e verificados.'
      runner.errors.empty? ? 0 : 1
    rescue OptionParser::ParseError, Error, CollectionPauses::Error, Date::Error, URI::InvalidURIError, JSON::ParserError,
           *TRANSIENT_NETWORK_ERRORS => e
      warn "[UNICAMP ERROR] #{e.class}: #{e.message}"
      1
    end
  end
end

exit UnicampMenus::CLI.run(ARGV) if $PROGRAM_NAME == __FILE__
