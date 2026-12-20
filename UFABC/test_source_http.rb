require 'minitest/autorun'
require 'stringio'
require 'net/http'
require 'nokogiri'
require_relative 'source_http'

class UfabcSourceTest < Minitest::Test
  URL = 'https://proap.ufabc.edu.br/nutricao-e-restaurantes-universitarios/cardapio-semanal'

  def fetch_with(responses)
    calls = 0
    test = self
    opener = lambda do |options, &block|
      test.assert_equal 20, options[:read_timeout]
      calls += 1
      response = responses.shift
      raise response if response.is_a?(Exception)
      block.call(StringIO.new(response))
    end
    result = nil
    source = Object.new
    source.define_singleton_method(:open, &opener)
    parse_uri = ->(url) { assert_equal URL, url; source }
    UfabcSource.stub(:URI, parse_uri) do
      UfabcSource.stub(:sleep, nil) { result = yield }
    end
    [result, calls]
  end

  def http_error(code)
    io = StringIO.new
    io.define_singleton_method(:status) { [code, 'test'] }
    OpenURI::HTTPError.new(code, io)
  end

  def test_recovers_after_timeout_and_temporary_server_error
    result, calls = fetch_with([Net::ReadTimeout.new, http_error('503'), 'Cardápio: Almoço']) { UfabcSource.get(URL) }
    assert_equal 'Cardápio: Almoço', result
    assert_equal 3, calls
  end

  def test_retries_invalid_content_without_returning_it
    result, calls = fetch_with(['Indisponível', 'Almoço']) { UfabcSource.get(URL) }
    assert_equal 'Almoço', result
    assert_equal 2, calls
  end

  def test_exhaustion_still_fails_the_collector
    fetch_with([Timeout::Error.new] * 3) do
      assert_raises(Timeout::Error) { UfabcSource.get(URL) }
    end
  end

  def test_permanent_http_error_is_not_retried
    fetch_with([http_error('404')]) do
      assert_raises(OpenURI::HTTPError) { UfabcSource.get(URL) }
    end
  end
end

require_relative 'menu_dates'

class UfabcMenuDatesTest < Minitest::Test
  def test_explicit_unavailability_is_recognized_inside_menu
    html = '<div class="cardapio-semanal"><div class="alert alert-warning espTopo"><strong></strong>Cardápio da semana indisponível</div></div>'
    assert_empty UfabcMenuDates.labels(Nokogiri::HTML(html).css('.cardapio-semanal'))
  end

  def test_missing_dates_without_notice_are_still_an_error
    html = '<div class="alert alert-warning">Cardápio da semana indisponível</div><div class="cardapio-semanal"></div>'
    assert_raises(RuntimeError) { UfabcMenuDates.labels(Nokogiri::HTML(html).css('.cardapio-semanal')) }
  end

  def test_resolves_previous_and_next_year_in_same_source_week
    assert_equal '2026-12-31', UfabcMenuDates.resolve('31/12', today: Date.new(2027, 1, 2))
    assert_equal '2027-01-01', UfabcMenuDates.resolve('01/01', today: Date.new(2026, 12, 30))
  end

  def test_refuses_invalid_and_stale_dates
    today = Date.new(2026, 12, 19)
    assert_raises(ArgumentError) { UfabcMenuDates.resolve('31/11', today: today) }
    assert_raises(ArgumentError) { UfabcMenuDates.resolve('01/11', today: today) }
  end
end
